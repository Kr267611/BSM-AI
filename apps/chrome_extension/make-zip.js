// Packs the extension into apps/web/public/bsm-ai-chrome.zip (stored, fixed dates: same files -> same bytes).
// Run after changing the extension: node make-zip.js
const fs = require("node:fs");
const path = require("node:path");

const FILES = ["manifest.json", "background.js", "content.js", "lib.js", "popup.html", "popup.js", "README.md"];
const FOLDER = "bsm-ai-chrome/";
const OUT = path.join(__dirname, "..", "web", "public", "bsm-ai-chrome.zip");

const TABLE = Array.from({ length: 256 }, (_, n) => {
  let c = n;
  for (let k = 0; k < 8; k++) c = c & 1 ? 0xedb88320 ^ (c >>> 1) : c >>> 1;
  return c >>> 0;
});
function crc32(buf) {
  let c = 0xffffffff;
  for (const b of buf) c = TABLE[(c ^ b) & 0xff] ^ (c >>> 8);
  return (c ^ 0xffffffff) >>> 0;
}

function build() {
  const local = [], central = [];
  let offset = 0;
  const DATE = 0x5b8f, TIME = 0; // 2025-12-15 00:00
  for (const f of FILES) {
    // LF only, so a Windows checkout (CRLF) and CI (LF) build the same bytes.
    const data = Buffer.from(fs.readFileSync(path.join(__dirname, f), "utf8").replace(/\r\n/g, "\n"), "utf8");
    const name = Buffer.from(FOLDER + f);
    const crc = crc32(data);
    const head = Buffer.alloc(30);
    head.writeUInt32LE(0x04034b50, 0); head.writeUInt16LE(20, 4); head.writeUInt16LE(0x0800, 6); head.writeUInt16LE(0, 8);
    head.writeUInt16LE(TIME, 10); head.writeUInt16LE(DATE, 12); head.writeUInt32LE(crc, 14);
    head.writeUInt32LE(data.length, 18); head.writeUInt32LE(data.length, 22); head.writeUInt16LE(name.length, 26);
    local.push(head, name, data);
    const cen = Buffer.alloc(46);
    cen.writeUInt32LE(0x02014b50, 0); cen.writeUInt16LE(20, 4); cen.writeUInt16LE(20, 6); cen.writeUInt16LE(0x0800, 8);
    cen.writeUInt16LE(0, 10); cen.writeUInt16LE(TIME, 12); cen.writeUInt16LE(DATE, 14); cen.writeUInt32LE(crc, 16);
    cen.writeUInt32LE(data.length, 20); cen.writeUInt32LE(data.length, 24); cen.writeUInt16LE(name.length, 28);
    cen.writeUInt32LE(offset, 42);
    central.push(cen, name);
    offset += head.length + name.length + data.length;
  }
  const cenBuf = Buffer.concat(central);
  const end = Buffer.alloc(22);
  end.writeUInt32LE(0x06054b50, 0); end.writeUInt16LE(FILES.length, 8); end.writeUInt16LE(FILES.length, 10);
  end.writeUInt32LE(cenBuf.length, 12); end.writeUInt32LE(offset, 16);
  return Buffer.concat([...local, cenBuf, end]);
}

module.exports = { build, OUT, FILES };
if (require.main === module) {
  fs.writeFileSync(OUT, build());
  console.log("wrote", OUT);
}
