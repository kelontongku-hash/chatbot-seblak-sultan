// Logika panel admin
const loginSection = document.getElementById('login-section');
const adminSection = document.getElementById('admin-section');
const loginError = document.getElementById('login-error');
const loginPassword = document.getElementById('login-password');
const loginBtn = document.getElementById('login-btn');

function showAdmin() {
  loginSection.classList.add('hidden');
  adminSection.classList.remove('hidden');
  loadRAGFiles();
}

// Jika sudah login (session masih aktif), langsung tampilkan panel
(async () => {
  try {
    const r = await fetch('/api/admin/session');
    const d = await r.json();
    if (d.logged_in) showAdmin();
  } catch (e) { /* abaikan */ }
})();

// Tab switching
const tabs = document.querySelectorAll('.tab');
const tabContents = document.querySelectorAll('.tab-content');

tabs.forEach(tab => {
  tab.addEventListener('click', () => {
    tabs.forEach(t => t.classList.remove('active'));
    tabContents.forEach(c => c.classList.remove('active'));
    tab.classList.add('active');
    document.getElementById(`tab-${tab.dataset.tab}`).classList.add('active');
  });
});

// --- Login ---
loginBtn.addEventListener('click', async () => {
  const password = loginPassword.value.trim();
  if (!password) {
    loginError.textContent = 'Password tidak boleh kosong';
    loginError.style.display = 'block';
    return;
  }

  try {
    const response = await fetch('/api/admin/login', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ password })
    });

    const data = await response.json();

    if (response.ok) {
      showAdmin();
    } else {
      loginError.textContent = data.error || 'Login gagal';
      loginError.style.display = 'block';
    }
  } catch (error) {
    loginError.textContent = 'Terjadi kesalahan';
    loginError.style.display = 'block';
  }
});

// Enter untuk login
loginPassword.addEventListener('keypress', (e) => {
  if (e.key === 'Enter') {
    loginBtn.click();
  }
});

// --- RAG Files ---
async function loadRAGFiles() {
  try {
    const response = await fetch('/api/admin/rag');
    const files = await response.json();

    const fileList = document.getElementById('file-list');
    if (files.length === 0) {
      fileList.innerHTML = '<p style="color: #666; margin-top: 16px;">Belum ada file pengetahuan</p>';
      return;
    }

    fileList.innerHTML = files.map(file => `
      <div class="file-item">
        <div class="file-info">
          <strong>${file.name}</strong>
          <small>${file.chunks} chunk • ${formatSize(file.size)}</small>
        </div>
        <button class="btn btn-danger" onclick="deleteFile('${file.name}')">Hapus</button>
      </div>
    `).join('');
  } catch (error) {
    console.error('Error loading RAG files:', error);
  }
}

function formatSize(bytes) {
  if (bytes < 1024) return bytes + ' B';
  if (bytes < 1024 * 1024) return (bytes / 1024).toFixed(1) + ' KB';
  return (bytes / (1024 * 1024)).toFixed(1) + ' MB';
}

document.getElementById('upload-rag-btn').addEventListener('click', async () => {
  const fileInput = document.getElementById('rag-file');
  const status = document.getElementById('rag-status');

  if (!fileInput.files.length) {
    status.textContent = 'Pilih file terlebih dahulu';
    status.className = 'status error';
    status.style.display = 'block';
    return;
  }

  const formData = new FormData();
  formData.append('file', fileInput.files[0]);

  status.textContent = 'Mengupload...';
  status.className = 'status';
  status.style.display = 'block';

  try {
    const response = await fetch('/api/admin/rag', {
      method: 'POST',
      body: formData
    });

    const data = await response.json();

    if (response.ok) {
      status.textContent = 'File berhasil diupload';
      status.className = 'status success';
      fileInput.value = '';
      loadRAGFiles();
    } else {
      status.textContent = 'Upload gagal: ' + (data.error || 'Unknown error');
      status.className = 'status error';
    }
  } catch (error) {
    status.textContent = 'Terjadi kesalahan saat upload';
    status.className = 'status error';
  }
});

async function deleteFile(filename) {
  if (!confirm(`Hapus file "${filename}"?`)) return;

  const status = document.getElementById('rag-status');
  status.style.display = 'none';

  try {
    const response = await fetch(`/api/admin/rag/${filename}`, {
      method: 'DELETE'
    });

    if (response.ok) {
      loadRAGFiles();
    } else {
      const data = await response.json();
      status.textContent = 'Gagal menghapus: ' + (data.error || 'Unknown error');
      status.className = 'status error';
      status.style.display = 'block';
    }
  } catch (error) {
    status.textContent = 'Terjadi kesalahan';
    status.className = 'status error';
    status.style.display = 'block';
  }
}

// --- Account ---
document.getElementById('change-password-btn').addEventListener('click', async () => {
  const newPassword = document.getElementById('new-password').value.trim();
  const status = document.getElementById('account-status');

  if (!newPassword) {
    status.textContent = 'Password baru tidak boleh kosong';
    status.className = 'status error';
    status.style.display = 'block';
    return;
  }

  if (newPassword.length < 6) {
    status.textContent = 'Password minimal 6 karakter';
    status.className = 'status error';
    status.style.display = 'block';
    return;
  }

  try {
    const response = await fetch('/api/admin/settings', {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ new_password: newPassword })
    });

    if (response.ok) {
      status.textContent = 'Password berhasil diubah';
      status.className = 'status success';
      document.getElementById('new-password').value = '';
    } else {
      status.textContent = 'Gagal mengubah password';
      status.className = 'status error';
    }
  } catch (error) {
    status.textContent = 'Terjadi kesalahan';
    status.className = 'status error';
  }
});
