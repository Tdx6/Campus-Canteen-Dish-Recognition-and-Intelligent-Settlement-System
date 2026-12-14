/* 通用前端工具 */
function showToast(message, type) {
  var el = document.getElementById('toast');
  if (!el) return;
  el.textContent = message;
  el.className = 'toast show ' + (type || 'success');
  clearTimeout(window._toastTimer);
  window._toastTimer = setTimeout(function () {
    el.className = 'toast';
  }, 2800);
}

async function apiPost(url, data) {
  var resp = await fetch(url, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(data || {})
  });
  return await resp.json();
}

async function apiForm(url, formData) {
  var resp = await fetch(url, { method: 'POST', body: formData });
  return await resp.json();
}

async function apiGet(url) {
  var resp = await fetch(url, { cache: 'no-store' });
  return await resp.json();
}

function handleResult(result, onSuccess) {
  if (result.ok) {
    showToast(result.message || '操作成功', 'success');
    if (onSuccess) onSuccess(result);
  } else {
    showToast(result.error || '操作失败', 'error');
  }
}

function escapeHtml(text) {
  return String(text == null ? '' : text).replace(/[&<>"']/g, function (ch) {
    return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[ch];
  });
}

function fmt(value, digits) {
  var n = Number(value || 0);
  return n.toFixed(digits == null ? 1 : digits);
}

function nutritionHtml(nutrition) {
  if (!nutrition) return '';
  return '<span class="nut-chip">🔥 ' + fmt(nutrition.calories, 0) + ' kcal</span>' +
    '<span class="nut-chip">🥩 蛋白 ' + fmt(nutrition.protein) + 'g</span>' +
    '<span class="nut-chip">🧈 脂肪 ' + fmt(nutrition.fat) + 'g</span>';
}

function nutritionBars(totals) {
  if (!totals) return '';
  var items = [
    { label: '热量', value: totals.calories, max: 900, unit: 'kcal', color: '#f59e0b' },
    { label: '蛋白质', value: totals.protein, max: 60, unit: 'g', color: '#2563eb' },
    { label: '脂肪', value: totals.fat, max: 35, unit: 'g', color: '#ef6a5b' },
    { label: '碳水', value: totals.carbs, max: 110, unit: 'g', color: '#7c5cd6' },
    { label: '纤维', value: totals.fiber, max: 15, unit: 'g', color: '#22a06b' }
  ];
  return items.map(function (item) {
    var pct = Math.min(100, Math.max(2, Number(item.value || 0) / item.max * 100));
    return '<div class="nut-bar-row"><span>' + item.label + '</span>' +
      '<div class="nut-bar"><i style="width:' + pct.toFixed(1) + '%;background:' + item.color + '"></i></div>' +
      '<b>' + fmt(item.value) + ' ' + item.unit + '</b></div>';
  }).join('');
}

/* 锚点式侧栏：点击后高亮跟随，避免第一项一直保持选中 */
document.addEventListener('DOMContentLoaded', function () {
  var nav = document.querySelector('.side-nav');
  if (!nav) return;
  function setActive(link) {
    nav.querySelectorAll('a').forEach(function (a) { a.classList.remove('active'); });
    if (link) link.classList.add('active');
  }
  nav.querySelectorAll('a[href^="#"]').forEach(function (link) {
    link.addEventListener('click', function () { setActive(link); });
  });
  var hash = location.hash;
  if (hash) {
    var target = nav.querySelector('a[href="' + hash + '"]');
    if (target) setActive(target);
  }
});
