// Unit test untuk formatBotText() di static/js/chat.js.
// Dijalankan: node tools/test_format.js
// Fungsi di chat.js diambil langsung dari file aslinya (bukan disalin),
// supaya test ini selalu ikut menguji kode yang benar-benar dipakai browser.
const fs = require('fs');
const path = require('path');

const chatJs = fs.readFileSync(
  path.join(__dirname, '..', 'static', 'js', 'chat.js'),
  'utf8'
);

// Ambil definisi escapeHtml + formatBotText saja (lewati bagian DOM).
const start = chatJs.indexOf('function escapeHtml');
const end = chatJs.indexOf('function addMessage');
if (start < 0 || end < 0 || end <= start) {
  console.error('GAGAL: escapeHtml/formatBotText tidak ditemukan di chat.js');
  process.exit(1);
}
const src = chatJs.slice(start, end);
const { escapeHtml, formatBotText } = new Function(
  src + '\nreturn { escapeHtml: escapeHtml, formatBotText: formatBotText };'
)();

const cases = [
  // [nama, input, output yang diharapkan]
  ['marker tunggal', 'Total: *Rp 45.000*',
    'Total: <strong>Rp 45.000</strong>'],
  ['dua marker', 'Jawab *iya* atau *boleh* ya.',
    'Jawab <strong>iya</strong> atau <strong>boleh</strong> ya.'],
  ['marker ganda (dari AI)', 'Hai **Kak**, ini *penting*',
    'Hai <strong>Kak</strong>, ini <strong>penting</strong>'],
  ['asteriks nyasar: perkalian', '2*3 = 6', '2*3 = 6'],
  ['asteriks nyasar: dikali spasi', 'Rp 45.000 * 2', 'Rp 45.000 * 2'],
  ['asteriks nyasar: tak berpasangan', 'Level 1*', 'Level 1*'],
  ['asteriks nyasar: isi kosong', 'a ** b', 'a ** b'],
  ['marker dengan spasi di dalam', 'a * b * c', 'a * b * c'],
  ['marker tidak melintasi baris', '*baris satu\ndua*', '*baris satu\ndua*'],
  ['XSS: tag script', '<script>alert(1)</script>',
    '&lt;script&gt;alert(1)&lt;/script&gt;'],
  ['XSS: atribut dengan kutip', 'Halo "x" dan \'y\'',
    'Halo &quot;x&quot; dan &#39;y&#39;'],
  ['ampersand biasa', 'Es & Kopi', 'Es &amp; Kopi'],

  // Pesan sungguhan dari data/orders.json (setelah .format()).
  ['pesan added dari orders.json',
    'Siap, Kak! 😊 Pesanan Kakak saya catat:\n\n' +
    '• Seblak Seafood — 2 × Rp 28.000 = Rp 56.000\n' +
    '──────────\nTotal: Rp 56.000\n\n' +
    'Sudah benar? Jawab *iya* atau *boleh* ya.',
    'Siap, Kak! 😊 Pesanan Kakak saya catat:\n\n' +
    '• Seblak Seafood — 2 × Rp 28.000 = Rp 56.000\n' +
    '──────────\nTotal: Rp 56.000\n\n' +
    'Sudah benar? Jawab <strong>iya</strong> atau <strong>boleh</strong> ya.'],
  ['header ringkasan', '🛒 *Pesanan Kakak*', '🛒 <strong>Pesanan Kakak</strong>'],
  ['pesan tanpa marker', 'Boleh minta teh dong.', 'Boleh minta teh dong.'],
];

let gagal = 0;
for (const [nama, input, harap] of cases) {
  const hasil = formatBotText(input);
  if (hasil === harap) {
    console.log('  OK    ' + nama);
  } else {
    gagal++;
    console.log('  GAGAL ' + nama);
    console.log('        input    : ' + JSON.stringify(input));
    console.log('        diharapkan: ' + JSON.stringify(harap));
    console.log('        aktual    : ' + JSON.stringify(hasil));
  }
}

// Tidak boleh ada satu pun karakter yang hilang dari teks asli.
// Perhatikan "2*3" di tengah: asteriksnya itu benar, bukan marker, jadi HARUS tetap ada.
const uji = 'Sudah benar? Jawab *iya* atau *boleh* ya. Total *Rp 45.000*. 2*3 = 6';
const teks = formatBotText(uji).replace(/<strong>/g, '').replace(/<\/strong>/g, '')
  .replace(/&amp;/g, '&');
const asli = 'Sudah benar? Jawab iya atau boleh ya. Total Rp 45.000. 2*3 = 6';
if (teks !== asli) {
  gagal++;
  console.log('  GAGAL karakter hilang');
  console.log('    diharapkan: ' + JSON.stringify(asli));
  console.log('    aktual    : ' + JSON.stringify(teks));
} else {
  console.log('  OK    tidak ada karakter hilang');
}

// --- Sapuan semua pesan di data/orders.json ---------------------------------
// 48 pasang tanda *...* ada di sana. Semua harus jadi <strong>,
// dan tidak boleh ada karakter yang hilang.
const orders = JSON.parse(
  fs.readFileSync(path.join(__dirname, '..', 'data', 'orders.json'), 'utf8')
);
const pesan = [];
for (const bagian of Object.values(orders)) {
  if (Array.isArray(bagian)) pesan.push(...bagian.filter(v => typeof v === 'string'));
  else if (bagian && typeof bagian === 'object') {
    for (const v of Object.values(bagian)) {
      if (typeof v === 'string') pesan.push(v);
      else if (Array.isArray(v)) pesan.push(...v.filter(x => typeof x === 'string'));
    }
  }
}

let sisaMarker = 0;
let jumlahMarker = 0;
for (const tpl of pesan) {
  // Ganti semua {placeholder} dengan nilai contoh biasa.
  const reply = tpl.replace(/\{[^}]*\}/g, 'CONTOH');
  const html = formatBotText(reply);
  const jumlahBold = (html.match(/<strong>/g) || []).length;
  jumlahMarker += (reply.match(/\*(?!\s)/g) || []).length;
  // Sisa asterisk yang bukan bagian dari marker bold = marker tak-Acuan.
  if (/\*/.test(html.replace(/<\/?strong>/g, ''))) {
    sisaMarker++;
    console.log('  GAGAL marker tak berubah: ' + JSON.stringify(tpl));
  }
  // Teks polos hasil render harus sama persis dengan aslinya tanpa marker.
  const polos = html.replace(/<\/?strong>/g, '').replace(/&amp;/g, '&')
    .replace(/&lt;/g, '<').replace(/&gt;/g, '>')
    .replace(/&quot;/g, '"').replace(/&#39;/g, "'");
  const asli = reply.replace(/\*(\S(?:[^*\n]*\S)?)\*/g, '$1');
  if (polos !== asli) {
    sisaMarker++;
    console.log('  GAGAL karakter hilang: ' + JSON.stringify(tpl));
    console.log('    asli : ' + JSON.stringify(asli));
    console.log('    polos: ' + JSON.stringify(polos));
  }
  if (jumlahBold > 0) {
    console.log('  OK    ' + jumlahBold + 'x bold — ' +
      tpl.slice(0, 46).replace(/\n/g, ' '));
  }
}
console.log('  template diperiksa: ' + pesan.length +
  ', marker diproses: ' + jumlahMarker +
  ', masalah: ' + sisaMarker);
if (sisaMarker > 0) gagal += sisaMarker;

console.log('\nescapeHtml("a&b") = ' + escapeHtml('a&b'));
console.log(gagal === 0 ? '\nSEMUA LULUS' : '\n' + gagal + ' TEST GAGAL');
process.exit(gagal === 0 ? 0 : 1);
