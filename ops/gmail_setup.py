"""Local admin helper. Requires Python 3, Tk and google-auth-oauthlib."""
import json
import logging
import re
import tkinter as tk
from tkinter import filedialog, messagebox, simpledialog
from pathlib import Path

from google_auth_oauthlib.flow import InstalledAppFlow

SCOPE = 'https://www.googleapis.com/auth/gmail.send'


def authorize(path, sender):
    config = json.loads(Path(path).read_text(encoding='utf-8-sig'))['installed']
    if not config['client_id'].endswith('.apps.googleusercontent.com') or not config['client_secret']:
        raise ValueError('Invalid desktop client')
    # Only use Google endpoints, even when opening a downloaded JSON file.
    client = {'installed': {
        'client_id': config['client_id'], 'client_secret': config['client_secret'],
        'auth_uri': 'https://accounts.google.com/o/oauth2/v2/auth',
        'token_uri': 'https://oauth2.googleapis.com/token',
        'redirect_uris': ['http://localhost']}}
    flow = InstalledAppFlow.from_client_config(client, [SCOPE], autogenerate_code_verifier=True)
    credentials = flow.run_local_server(
        host='127.0.0.1', port=0, timeout_seconds=300, prompt='consent',
        login_hint=sender, access_type='offline', authorization_prompt_message=None,
        success_message='Kembali ke aplikasi pengaturan PPA CONNECT untuk melihat hasil.')
    if not credentials.refresh_token or set(credentials.granted_scopes or [SCOPE]) != {SCOPE}:
        raise ValueError('Missing refresh token or unexpected permissions')
    return {'PPA_EMAIL_PROVIDER':'gmail', 'PPA_EMAIL_FROM':sender,
            'GMAIL_CLIENT_ID':config['client_id'], 'GMAIL_CLIENT_SECRET':config['client_secret'],
            'GMAIL_REFRESH_TOKEN':credentials.refresh_token}


def main():
    logging.disable(logging.CRITICAL)
    root = tk.Tk()
    root.withdraw()
    root.title('PPA CONNECT • Gmail')
    path = filedialog.askopenfilename(title='Pilih JSON OAuth Desktop dari Google Cloud',
                                      filetypes=[('OAuth Desktop','*.json')])
    if not path:
        return
    sender = simpledialog.askstring('PPA CONNECT', 'Masukkan Gmail khusus. Pilih akun yang sama di browser.')
    if not sender:
        return
    sender = sender.strip().lower()
    if not re.fullmatch(r'[a-z0-9.]+@gmail\.com', sender):
        messagebox.showerror('Alamat tidak valid','Gunakan alamat Gmail khusus tanpa nama tampilan.')
        return
    try:
        values = authorize(path, sender)
    except Exception:
        messagebox.showerror('Otorisasi gagal','Periksa JSON Desktop, akun penguji dan izin gmail.send. Ulangi dalam 5 menit.')
        return
    root.deiconify()
    tk.Label(root, text='Salin nilai ke Railway Variables satu per satu.\nJangan bagikan isi clipboard.',
             padx=18, pady=14).grid(row=0,columnspan=2)
    status = tk.StringVar()
    def copy(key):
        root.clipboard_clear()
        root.clipboard_append(values[key])
        status.set(key + ' disalin')
    for row,key in enumerate(values,1):
        tk.Label(root,text=key).grid(row=row,column=0,sticky='w',padx=12)
        tk.Button(root,text='Salin nilai',command=lambda k=key:copy(k)).grid(row=row,column=1,padx=12,pady=4)
    tk.Label(root,textvariable=status).grid(row=6,columnspan=2,pady=8)
    def finish():
        try:
            if root.clipboard_get() in values.values():
                root.clipboard_clear()
        except tk.TclError:
            pass
        root.destroy()
    root.protocol('WM_DELETE_WINDOW',finish)
    tk.Button(root,text='Selesai',command=finish).grid(row=7,columnspan=2,pady=8)
    root.mainloop()


if __name__ == '__main__':
    main()
