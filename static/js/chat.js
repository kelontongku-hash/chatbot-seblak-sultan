// Logika frontend chatbot
const chatArea = document.getElementById('chat-area');
const chatForm = document.getElementById('chat-form');
const messageInput = document.getElementById('message-input');
const themeButtons = document.querySelectorAll('.theme-switcher button');
const themeStyle = document.getElementById('theme-style');

// Riwayat percakapan pegang server (data/chats/ per sesi cookie chat_id),
// jadi refresh, tab baru, bahkan restart server tetap menyambung. Client
// hanya merender ulang saat halaman dimuat — tidak mengirim ulang.

// --- Pulihkan riwayat dari server saat halaman dimuat ---
async function restoreHistory() {
  try {
    const response = await fetch('/api/chat/history');
    if (!response.ok) return;
    const data = await response.json();
    if (!Array.isArray(data.messages)) return;
    data.messages.forEach(m => {
      if (!m || !m.content) return;
      addMessage(m.content, m.role === 'assistant' ? 'bot' : 'user');
    });
  } catch (error) {
    console.warn('Riwayat chat gagal dimuat:', error);
  }
}
// Promise-nya ditunggu sendMessage agar pesan baru tidak nyelip sebelum
// riwayat lama selesai dirender.
const restorePromise = restoreHistory();

// --- Tema ---
const THEMES = ['manis', 'pedas', 'segar'];

function setTheme(theme) {
  if (!THEMES.includes(theme)) theme = 'pedas';
  // Hapus semua class tema dari body
  THEMES.forEach(t => document.body.classList.remove(`theme-${t}`));

  // Tambahkan class tema baru
  document.body.classList.add(`theme-${theme}`);

  // Ganti stylesheet
  themeStyle.href = `/static/css/${theme}.css`;

  // Update active button
  themeButtons.forEach(btn => {
    btn.classList.toggle('active', btn.dataset.theme === theme);
  });

  // Simpan pilihan di localStorage
  localStorage.setItem('chatbot-theme', theme);
}

// Load tema dari localStorage atau default ke pedas
const savedTheme = localStorage.getItem('chatbot-theme') || 'pedas';
setTheme(savedTheme);

// Event listener untuk tombol tema
themeButtons.forEach(btn => {
  btn.addEventListener('click', () => {
    setTheme(btn.dataset.theme);
  });
});

// --- Health check ---
async function checkServerHealth() {
  try {
    const response = await fetch('/api/health');
    if (response.ok) {
      console.log('Server healthy');
      return true;
    }
  } catch (error) {
    console.error('Server not reachable:', error);
  }
  return false;
}

checkServerHealth().then(online => {
  if (!online) {
    console.warn('⚠️ Server tidak terdeteksi! Pastikan Flask berjalan di http://localhost:5000');
  }
});

// --- Chat ---
// Escape dulu: memakai innerHTML membuat HTML tidak lagi aman by default
// seperti dulu (textContent). Tanpa escaping ini, balasannya jadi celah XSS.
function escapeHtml(s) {
  return String(s)
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;');
}

// Tanda *teks* dan **teks** dari data/orders.json (dan dari balasan AI)
// dirender jadi benar-benar tebal — asteriksnya sendiri tidak ditampilkan.
// Sengaja konservatif supaya tidak ada karakter yang hilang:
//  - isi harus tidak kosong dan tidak mengandung baris baru
//  - ' *' (bintang yg diikuti spasi) bukan marker buka
//  - '* ' (bintang yg didahului spasi) bukan marker tutup
// Asteriks nyasar seperti "2*3" atau "Rp 45.000 * 2" tetap tampil apa adanya.
function formatBotText(text) {
  return escapeHtml(text).replace(
    /\*\*(\S(?:[^*\n]*\S)?)\*\*|\*(\S(?:[^*\n]*\S)?)\*/g,
    (match, bold, italic) => '<strong>' + (bold !== undefined ? bold : italic) + '</strong>'
  );
}

function addMessage(text, sender) {
  const msg = document.createElement('div');
  msg.className = `message ${sender}`;
  // Hanya pesan bot yang dirender. Pesan user tetap apa adanya
  // (apa yang diketik tampil persis seperti diketik).
  if (sender === 'bot') {
    msg.innerHTML = formatBotText(text);
  } else {
    msg.textContent = text;
  }
  chatArea.appendChild(msg);
  chatArea.scrollTop = chatArea.scrollHeight;
  return msg;
}

function showTyping() {
  const typing = document.createElement('div');
  typing.className = 'typing';
  typing.innerHTML = '<span></span><span></span><span></span>';
  chatArea.appendChild(typing);
  chatArea.scrollTop = chatArea.scrollHeight;
  return typing;
}

function hideTyping(typing) {
  if (typing && typing.parentNode) {
    typing.parentNode.removeChild(typing);
  }
}

// Teks UI dari server (data/ui.json) — fallback bila endpoint gagal.
window.UI_TEXT = window.UI_TEXT || {
  timeout: 'Maaf, permintaan timeout. Coba lagi nanti.',
  connection_failed: 'Maaf, koneksi ke server gagal.',
  request_error: 'Maaf, terjadi kesalahan: {detail}',
  empty_reply: 'Maaf, tidak ada jawaban dari server.',
  server_error_prefix: 'Maaf: ',
  input_placeholder: 'Ketik pesan...',
  send_label: 'Kirim'
};

// Tombol cepat (quick reply) dari server — dipakai fitur pemesanan.
const quickRepliesEl = document.getElementById('quick-replies');

function renderQuickReplies(options) {
  if (!quickRepliesEl) return;
  quickRepliesEl.innerHTML = '';
  if (!Array.isArray(options) || options.length === 0) {
    quickRepliesEl.classList.remove('visible');
    return;
  }
  options.forEach(label => {
    const btn = document.createElement('button');
    btn.type = 'button';
    btn.className = 'quick-reply-btn';
    btn.textContent = label;
    btn.addEventListener('click', () => {
      renderQuickReplies([]);
      sendMessage(label);
    });
    quickRepliesEl.appendChild(btn);
  });
  quickRepliesEl.classList.add('visible');
  chatArea.scrollTop = chatArea.scrollHeight;
}
if (messageInput && window.UI_TEXT.input_placeholder) {
  messageInput.placeholder = window.UI_TEXT.input_placeholder;
}
async function sendMessage(message) {
  // Tunggu riwayat lama selesai dimuat agar urutan pesan benar
  await restorePromise;

  // Tampilkan pesan user
  addMessage(message, 'user');

  // Tombol cepat lama disembunyikan selama menunggu jawaban
  renderQuickReplies([]);

  // Tampilkan typing indicator
  const typing = showTyping();

  try {
    // Kirim ke backend dengan timeout
    const controller = new AbortController();
    const timeoutId = setTimeout(() => controller.abort(), 30000); // 30 detik timeout

    const response = await fetch('/api/chat', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ message: message }),
      signal: controller.signal
    });

    clearTimeout(timeoutId);

    if (!response.ok) {
      throw new Error(`HTTP ${response.status}: ${response.statusText}`);
    }

    const data = await response.json();

    // Sembunyikan typing
    hideTyping(typing);

    // Server menganggap ini pengunjung baru (idle > session_idle_minutes):
    // layar dibersihkan lalu pesan tadi ditampilkan ulang sebagai pembuka.
    if (data.new_session) {
      chatArea.innerHTML = '';
      addMessage(message, 'user');
    }

    // Tampilkan jawaban bot
    if (data.reply && data.reply.trim() !== '') {
      addMessage(data.reply, 'bot');
      renderQuickReplies(data.quick_replies);
    } else if (data.error) {
      // Ada error dari server
      addMessage(UI_TEXT.server_error_prefix + data.error, 'bot');
    } else {
      // Reply kosong
      addMessage(UI_TEXT.empty_reply, 'bot');
    }
  } catch (error) {
    hideTyping(typing);

    if (error.name === 'AbortError') {
      addMessage(UI_TEXT.timeout, 'bot');
    } else if (error.message.includes('Failed to fetch')) {
      addMessage(UI_TEXT.connection_failed, 'bot');
    } else {
      addMessage(UI_TEXT.request_error.replace('{detail}', error.message), 'bot');
    }
  }
}

// Event listener untuk form
chatForm.addEventListener('submit', (e) => {
  e.preventDefault();
  const message = messageInput.value.trim();
  if (!message) return;

  messageInput.value = '';
  sendMessage(message);
});

// Enter untuk kirim pesan
messageInput.addEventListener('keypress', (e) => {
  if (e.key === 'Enter' && !e.shiftKey) {
    e.preventDefault();
    chatForm.dispatchEvent(new Event('submit', { bubbles: true, cancelable: true }));
  }
});

// Fokus ke input saat halaman dimuat
messageInput.focus();

// --- Tombol "Chat Baru": reset manual (riwayat + keranjang) ---
const newChatBtn = document.getElementById('new-chat-btn');
if (newChatBtn) {
  newChatBtn.addEventListener('click', async () => {
    if (!confirm('Mulai sesi chat baru? Riwayat dan keranjang pesanan sesi ini akan dihapus.')) return;
    try {
      await fetch('/api/chat/clear', { method: 'POST' });
    } catch (error) {
      console.warn('Gagal memulai sesi baru:', error);
    }
    await restorePromise;   // jangan menyela restore yang mungkin masih jalan
    chatArea.innerHTML = '';
    renderQuickReplies([]);
    messageInput.focus();
  });
}
