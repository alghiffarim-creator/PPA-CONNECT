// RFC 6238 fixture for backend/tests/sealed_server.py only.
const {createHmac} = require('node:crypto');
module.exports = function fixtureOtp(now = Date.now()) {
  const step = Buffer.alloc(8);
  step.writeBigUInt64BE(BigInt(Math.floor(now / 30000)));
  const mac = createHmac('sha1', '12345678901234567890').update(step).digest();
  const number = mac.readUInt32BE(mac[19] & 15) & 0x7fffffff;
  return String(number % 1000000).padStart(6, '0');
};
