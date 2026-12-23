import UIKit
import Capacitor
import CoreLocation
import JavaScriptCore
import UserNotifications

class RadarController: CAPBridgeViewController {
    override func capacitorDidLoad() {
        bridge?.registerPluginInstance(RadarPlugin())
    }
}

private typealias Payload = [String: Any]
private let origin = "https://ppa-connect-production.up.railway.app"
private let radius = "/api/field/me/radius"

private final class NoRedirect: NSObject, URLSessionTaskDelegate {
    func urlSession(_ session: URLSession, task: URLSessionTask,
                    willPerformHTTPRedirection response: HTTPURLResponse, newRequest request: URLRequest,
                    completionHandler: @escaping (URLRequest?) -> Void) {
        completionHandler(nil)
    }
}

// All session state and Core Location callbacks live on the main queue.
// No login token, sample or permission to resume survives process termination.
@objc(RadarPlugin)
public final class RadarPlugin: CAPPlugin, CAPBridgedPlugin, CLLocationManagerDelegate {
    public let identifier = "RadarPlugin"
    public let jsName = "Radar"
    public let pluginMethods: [CAPPluginMethod] = ["login","status","start","stop","reply","logout"].map {
        CAPPluginMethod(name: $0, returnType: CAPPluginReturnPromise)
    }
    private let http = URLSession(configuration: .ephemeral, delegate: NoRedirect(), delegateQueue: .main)
    private let gps = CLLocationManager()
    private let alerts = UNUserNotificationCenter.current()
    private var token = "", key = "", message = "Belum berbagi", network = "—", quality = "—"
    private var shift = 0, sequence = 0, last: Int64 = 0
    private var prompt: Payload?
    private var timer: Timer?
    private var generation = UUID()
    private var active = false, pending = false, paused = false, reconnect = false
    private var deadline = Date.distantFuture, end = Date.distantFuture, resume: Date?
    private var next = Date.distantPast, fresh = Date.distantPast, signal = Date.distantPast
    private var retry: Double = 2
    private var filter: JSContext?
    private var masked = false
    private var permissionCall: CAPPluginCall?

    public override func load() {
        gps.delegate = self
        gps.desiredAccuracy = kCLLocationAccuracyBest
        gps.distanceFilter = kCLDistanceFilterNone
        gps.showsBackgroundLocationIndicator = true
        gps.pausesLocationUpdatesAutomatically = false
        UIDevice.current.isBatteryMonitoringEnabled = true
        NotificationCenter.default.addObserver(self, selector: #selector(awake),
            name: UIApplication.didBecomeActiveNotification, object: nil)
    }

    private func request(_ path: String, _ body: Payload? = nil,
                         completion: @escaping (Int, Payload) -> Void) {
        var req = URLRequest(url: URL(string: origin + path)!, cachePolicy: .reloadIgnoringLocalCacheData, timeoutInterval: 10)
        if !token.isEmpty { req.setValue("Bearer " + token, forHTTPHeaderField: "Authorization") }
        if let body = body {
            req.httpMethod = "POST"
            req.setValue("application/json", forHTTPHeaderField: "Content-Type")
            guard let bytes = try? JSONSerialization.data(withJSONObject: body) else { completion(400, [:]); return }
            req.httpBody = bytes
        }
        http.dataTask(with: req) { data, response, _ in
            let code = (response as? HTTPURLResponse)?.statusCode ?? 0
            let json = data.flatMap { try? JSONSerialization.jsonObject(with: $0) } as? Payload
            completion(code, json ?? [:])
        }.resume()
    }

    @objc func login(_ call: CAPPluginCall) {
        DispatchQueue.main.async {
            guard self.token.isEmpty else { call.reject("Sudah masuk"); return }
            self.request("/api/auth/login", ["email":call.getString("email") ?? "",
                "password":call.getString("password") ?? "", "otp":call.getString("otp") ?? ""]) { code, data in
                if code == 428 {
                    call.reject("Masukkan kode Authenticator atau kode pemulihan.", "MFA_REQUIRED")
                    return
                }
                guard code == 200, self.token.isEmpty, let value = data["access_token"] as? String else {
                    call.reject("Periksa akun, OTP dan koneksi."); return
                }
                self.token = value
                self.message = "Mulai saat shift aktif."
                call.resolve()
            }
        }
    }

    @objc func status(_ call: CAPPluginCall) {
        DispatchQueue.main.async {
            var data: Payload = ["server":origin, "login":!self.token.isEmpty, "active":self.active,
                "message":self.message, "gps":self.quality, "network":self.network, "last":self.last]
            data["prompt"] = self.prompt
            call.resolve(data)
        }
    }

    private var authorized: Bool {
        let state = gps.authorizationStatus
        return (state == .authorizedAlways || state == .authorizedWhenInUse) && gps.accuracyAuthorization == .fullAccuracy
    }

    @objc func start(_ call: CAPPluginCall) {
        DispatchQueue.main.async {
            guard call.getBool("consent") == true, UIApplication.shared.applicationState == .active,
                  !self.token.isEmpty, !self.active, self.permissionCall == nil else {
                call.reject("Buka aplikasi dan setujui sesi terlebih dahulu."); return
            }
            self.permissionCall = call
            if self.gps.authorizationStatus == .notDetermined { self.gps.requestWhenInUseAuthorization() }
            else { self.awake() }
        }
    }

    public func locationManagerDidChangeAuthorization(_ manager: CLLocationManager) {
        if active && !authorized { finish("Izin lokasi dicabut.") }
        awake()
    }

    @objc private func awake() {
        guard UIApplication.shared.applicationState == .active else { return }
        if active { tick(); return }
        guard let call = permissionCall, gps.authorizationStatus != .notDetermined else { return }
        permissionCall = nil
        guard authorized else { call.reject("Izinkan lokasi presisi saat aplikasi digunakan."); return }
        active = true
        last = 0
        message = "Memeriksa shift…"
        let id = generation
        let auto = call.getBool("autoResume") == true
        call.resolve()
        request(radius) { code, data in
            guard self.generation == id else { return }
            guard code == 200, data["protocol"] as? Int == 10, let plan = data["plan"] as? Payload,
                  let shift = data["shift"] as? Int, let version = plan["version"] as? String,
                  plan["policy"] as? String == "wara-k6-musala", plan["scope"] as? String == "compound-v2",
                  let script = Bundle.main.url(forResource: "waraGeometry", withExtension: "js"),
                  let source = try? String(contentsOf: script, encoding: .utf8), let js = JSContext()
            else { self.finish("Periksa shift aktif, akun dan peta Wara."); return }
            // The bundled pure geometry function is independent of WebKit and never performs I/O.
            js.evaluateScript(source.replacingOccurrences(of: "export function ", with: "function "))
            guard js.exception == nil, js.objectForKeyedSubscript("locateWara")?.isObject == true else {
                self.finish("Filter peta belum tersedia."); return
            }
            js.setObject(plan, forKeyedSubscript: "plan" as NSString)
            self.filter = js
            self.shift = shift
            let sent = Date()
            self.request(radius + "/start", ["shift":shift,"version":version,"precise":true,
                "accepted_policy":"wara-k6-musala","scope":"compound-v2","auto_resume":auto,
                "stationary":call.getBool("stationary") ?? false]) { code, data in
                guard self.generation == id else {
                    if let k = data["key"] as? String { self.request(radius + "/stop", ["shift":shift,"key":k]) { _,_ in } }
                    return
                }
                guard code == 200, let k = data["key"] as? String, let seconds = data["seconds"] as? Double else {
                    self.finish("Shift atau koneksi tidak tersedia."); return
                }
                self.key = k
                self.deadline = sent.addingTimeInterval(seconds)
                self.end = self.deadline
                if auto, let delay = data["resume_in"] as? Double, let total = data["end_in"] as? Double {
                    self.resume = Date().addingTimeInterval(delay + 1)
                    self.end = sent.addingTimeInterval(total)
                }
                guard UIApplication.shared.applicationState == .active, self.authorized, Date() < self.deadline else {
                    self.finish("Mulai saat aplikasi terbuka dan shift aktif."); return
                }
                self.startGPS()
                self.timer = Timer.scheduledTimer(withTimeInterval: 1, repeats: true) { [weak self] _ in self?.tick() }
                self.alerts.requestAuthorization(options: [.alert,.sound]) { granted,_ in
                    DispatchQueue.main.async {
                        if granted, self.generation == id, let date = self.resume {
                            self.notify("lunch","Jika GPS masih dijeda, buka PPA Radar untuk melanjutkan shift.",date)
                        }
                    }
                }
            }
        }
    }

    private func notify(_ id: String, _ body: String, _ date: Date? = nil) {
        let content = UNMutableNotificationContent()
        content.title = "PPA Radar V10"
        content.body = body
        content.sound = .default
        let trigger = date.map { UNTimeIntervalNotificationTrigger(timeInterval: max(1,$0.timeIntervalSinceNow), repeats:false) }
        alerts.add(UNNotificationRequest(identifier:id, content:content, trigger:trigger), withCompletionHandler:nil)
    }

    private func startGPS() {
        paused = false
        reconnect = false
        masked = false
        fresh = Date()
        next = fresh
        signal = fresh
        network = "Terhubung"
        message = "Menunggu dua bacaan aman"
        gps.allowsBackgroundLocationUpdates = true
        gps.startUpdatingLocation()
    }

    private func tick() {
        guard active, !key.isEmpty else { return }
        let now = Date()
        if !authorized || now >= end { finish("Shift atau izin berakhir."); return }
        if now >= deadline {
            guard let after = resume else { finish("Shift dijeda atau selesai."); return }
            if !paused {
                gps.stopUpdatingLocation()
                paused = true
                prompt = nil
                quality = "Nonaktif"
                message = "Istirahat · GPS dijeda"
                next = after
            }
            if now < after { return }
        }
        if !pending && now >= next && (paused || reconnect || now.timeIntervalSince(signal) >= 40) {
            send(nil)
        }
    }

    public func locationManager(_ manager: CLLocationManager, didUpdateLocations locations: [CLLocation]) {
        tick()
        let now = Date()
        guard active, !paused, !pending, !reconnect, !key.isEmpty, now < deadline,
              let p = locations.last, p.timestamp >= fresh, (0...8).contains(now.timeIntervalSince(p.timestamp)),
              p.horizontalAccuracy > 0 else { return }
        let coords = ["latitude":p.coordinate.latitude,"longitude":p.coordinate.longitude,"accuracy":p.horizontalAccuracy]
        guard let js = filter, let plan = js.objectForKeyedSubscript("plan"),
              let locate = js.objectForKeyedSubscript("locateWara") else {
            finish("Filter peta tidak tersedia."); return
        }
        let result = locate.call(withArguments: [coords,plan])?.toDictionary() as? Payload
        quality = "±" + String(Int(ceil(p.horizontalAccuracy))) + " m"
        let permitted = result?["status"] as? String == "inside"
        if now < next && (permitted || masked) { return }
        masked = !permitted
        fresh = p.timestamp.addingTimeInterval(0.001)
        var value = permitted ? result?["position"] as? Payload : nil
        value?["sampled"] = Int64(p.timestamp.timeIntervalSince1970 * 1000)
        let battery = UIDevice.current.batteryLevel
        let low = ProcessInfo.processInfo.isLowPowerModeEnabled || (battery >= 0 && battery <= 0.2)
        next = now.addingTimeInterval(low ? 35 : (p.speed >= 0 && p.speed < 0.6 ? 30 : 12))
        send(value)
    }

    public func locationManager(_ manager: CLLocationManager, didFailWithError error: Error) {
        if !authorized { finish("Izin GPS tidak tersedia."); return }
        if active && !key.isEmpty && !paused && !pending && Date() < deadline && Date() >= next { send(nil) }
    }

    private var fields: Payload { ["shift":shift,"key":key] }
    private func send(_ position: Payload?) {
        let id = generation, sent = Date(), resuming = paused
        sequence += 1
        pending = true
        var data = fields
        data["sequence"] = sequence
        data["position"] = position
        data["unavailable"] = position == nil
        request(radius + "/inside",data) { code, result in
            guard id == self.generation else { return }
            self.pending = false
            if !resuming && Date() >= self.deadline { self.tick(); return }
            if code == 0 || code >= 500 || code == 429 || (code == 409 && position != nil) {
                self.reconnect = true
                self.network = "Koneksi terputus"
                self.prompt = nil
                self.next = Date().addingTimeInterval(self.retry)
                self.retry = min(32,self.retry*2)
                return
            }
            guard code == 200, let seconds = result["seconds"] as? Double, self.authorized,
                  Date() < self.end else { self.finish("Sesi atau shift berakhir."); return }
            if resuming {
                self.resume = nil
                self.deadline = self.end
                self.alerts.removePendingNotificationRequests(withIdentifiers:["lunch"])
            }
            self.deadline = min(self.deadline, sent.addingTimeInterval(seconds))
            self.network = "Terhubung"
            self.retry = 2
            self.signal = sent
            if resuming { self.startGPS(); return }
            if self.reconnect { self.next = Date(); self.fresh = Date(); self.reconnect = false }
            if let stamp = position?["sampled"] as? Int64 { self.last = stamp }
            self.message = position == nil ? "Pin disembunyikan" :
                (result["visible"] as? Bool == true ? "Posisi dibagikan" : "Menunggu bacaan kedua")
            let old = self.prompt?["id"] as? String
            self.prompt = result["prompt"] as? Payload
            if let current = self.prompt?["id"] as? String, old != current {
                self.notify("check","Admin Wara meminta konfirmasi. Buka PPA Radar untuk menjawab.")
            }
        }
    }

    private func finish(_ reason: String) {
        generation = UUID()
        permissionCall?.reject(reason)
        permissionCall = nil
        timer?.invalidate()
        timer = nil
        gps.stopUpdatingLocation()
        alerts.removePendingNotificationRequests(withIdentifiers:["lunch","check"])
        if !key.isEmpty { request(radius + "/stop",fields) { _,_ in } }
        active = false
        pending = false
        reconnect = false
        paused = false
        resume = nil
        filter = nil
        prompt = nil
        key = ""
        sequence = 0
        retry = 2
        message = reason
        network = "Berbagi berhenti"
        quality = "—"
    }

    @objc func stop(_ call: CAPPluginCall) {
        DispatchQueue.main.async { self.finish("Berbagi dihentikan."); call.resolve() }
    }

    @objc func logout(_ call: CAPPluginCall) {
        DispatchQueue.main.async {
            self.finish("Keluar")
            self.last = 0
            self.request("/api/auth/logout",[:]) { code,_ in
                if code == 200 { call.resolve() } else { call.reject("Keluar lokal. Pencabutan server belum terkonfirmasi.") }
            }
            self.token = ""
        }
    }

    @objc func reply(_ call: CAPPluginCall) {
        DispatchQueue.main.async {
            guard let episode = self.prompt?["id"] as? String, let answer = call.getString("answer") else {
                call.reject("Konfirmasi sudah berakhir."); return
            }
            var data = self.fields
            data["episode"] = episode
            data["answer"] = answer
            let id = self.generation
            self.request(radius + "/reply",data) { code,_ in
                if answer == "Istirahat" {
                    if code == 200 { call.resolve() } else { call.reject("Berbagi dihentikan. Konfirmasi belum terkirim.") }
                    return
                }
                guard self.generation == id, code == 200 else { call.reject("Jawaban belum terkirim."); return }
                self.prompt = nil
                call.resolve()
            }
            if answer == "Istirahat" { self.finish("Istirahat") }
        }
    }
}
