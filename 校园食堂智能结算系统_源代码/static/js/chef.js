/* 厨师结算台：按份结算 / 整盘称重 / 菜单同步 / 结算记录 */
var CHEF_PAGE = window.CHEF_PAGE || '';
var BLANK_IMG = 'data:image/gif;base64,R0lGODlhAQABAIAAAAAAAP///ywAAAAAAQABAAACAUwAOw==';
var WEIGH_RATE = Number(window.WEIGH_RATE || 0);

function byId(id) { return document.getElementById(id); }
function findDish(list, id) {
  return (list || []).find(function (d) { return Number(d.id) === Number(id); });
}
function nutritionTotals(items) {
  var totals = { calories: 0, protein: 0, fat: 0, carbs: 0, fiber: 0 };
  (items || []).forEach(function (item) {
    var n = item.nutrition || {};
    Object.keys(totals).forEach(function (key) { totals[key] += Number(n[key] || 0); });
  });
  return totals;
}

/* ---------------- 按份结算 ---------------- */
var pieceCart = window.INITIAL_CART || { items: [], count: 0, total: 0 };
var pieceDishes = window.PIECE_DISHES || [];

function renderPieceCart(data) {
  pieceCart = data;
  var box = byId('cartItems');
  if (!box) return;
  box.innerHTML = '';
  (data.items || []).forEach(function (item) {
    var row = document.createElement('div');
    row.className = 'cart-item';
    row.innerHTML =
      '<img class="cart-thumb" src="' + escapeHtml(item.image_url || BLANK_IMG) + '" alt="">' +
      '<div class="cart-main"><span class="ci-name">' + escapeHtml(item.name) + '</span>' +
      '<span class="ci-meta">¥' + Number(item.price).toFixed(2) + '/份 · 约 ' +
      fmt(item.calories, 0) + ' kcal</span></div>' +
      '<div class="qty-control">' +
        '<button type="button" data-act="minus" data-id="' + item.dish_id + '">−</button>' +
        '<span>' + item.qty + '</span>' +
        '<button type="button" data-act="plus" data-id="' + item.dish_id + '">＋</button>' +
      '</div>' +
      '<span class="ci-price">¥' + Number(item.line_total || 0).toFixed(2) + '</span>' +
      '<button type="button" class="btn btn-danger btn-xs" data-act="remove" data-id="' + item.dish_id + '">删</button>';
    box.appendChild(row);
  });

  byId('cartEmpty').style.display = (data.items || []).length ? 'none' : 'block';
  byId('cartNutrition').innerHTML = (data.items || []).length
    ? nutritionBars(nutritionTotals(data.items)) : '';
  byId('itemCount').textContent = data.count || 0;
  byId('pieceStatsTotal').textContent = '¥' + Number(data.total || 0).toFixed(2);
  byId('cartTotal').textContent = '¥' + Number(data.total || 0).toFixed(2);
  byId('trayBadge').textContent = (data.count || 0) + ' 份';
}

async function addPieceDish(id) {
  var result = await apiPost('/chef/cart/add', { dish_id: Number(id), qty: 1, mode: 'piece' });
  if (result.ok) {
    renderPieceCart(result);
    var dish = findDish(pieceDishes, id);
    showToast('已加入 1 份' + (dish ? '「' + dish.name + '」' : ''), 'success');
  } else {
    showToast(result.error, 'error');
  }
}

function initPieces() {
  byId('cartItems').addEventListener('click', async function (e) {
    var btn = e.target.closest('button[data-act]');
    if (!btn) return;
    var id = Number(btn.getAttribute('data-id'));
    var act = btn.getAttribute('data-act');
    var item = (pieceCart.items || []).find(function (i) { return Number(i.dish_id) === id; });
    if (!item) return;
    var qty = act === 'minus' ? Number(item.qty) - 1 : act === 'plus' ? Number(item.qty) + 1 : 0;
    var result = await apiPost('/chef/cart/update', { dish_id: id, qty: qty, mode: 'piece' });
    if (result.ok) renderPieceCart(result); else showToast(result.error, 'error');
  });

  byId('pieceDishGrid').addEventListener('click', function (e) {
    var btn = e.target.closest('button[data-add]');
    if (btn) addPieceDish(btn.getAttribute('data-add'));
  });

  var activeFilter = 'all';
  function applyFilter() {
    var keyword = (byId('pieceSearch').value || '').trim().toLowerCase();
    byId('pieceDishGrid').querySelectorAll('.dish-card').forEach(function (card) {
      var type = card.getAttribute('data-type') || '';
      var text = (card.getAttribute('data-name') || '') + ' ' +
        (card.getAttribute('data-taste') || '') + ' ' + (card.getAttribute('data-tags') || '');
      var show = (activeFilter === 'all' || type === activeFilter) && text.toLowerCase().indexOf(keyword) >= 0;
      card.style.display = show ? '' : 'none';
    });
  }
  byId('pieceFilterRow').addEventListener('click', function (e) {
    var chip = e.target.closest('.chip');
    if (!chip) return;
    activeFilter = chip.getAttribute('data-filter') || 'all';
    byId('pieceFilterRow').querySelectorAll('.chip').forEach(function (c) { c.classList.remove('active'); });
    chip.classList.add('active');
    applyFilter();
  });
  byId('pieceSearch').addEventListener('input', applyFilter);

  byId('clearCartBtn').addEventListener('click', async function () {
    var result = await apiPost('/chef/cart/clear', { mode: 'piece' });
    if (result.ok) { renderPieceCart(result); showToast('托盘已清空', 'success'); }
  });

  byId('checkoutBtn').addEventListener('click', async function () {
    if (!pieceCart.count) return showToast('托盘为空，请先添加菜品', 'error');
    if (!confirm('确认按份结算，合计 ¥' + Number(pieceCart.total).toFixed(2) + '？')) return;
    var result = await apiPost('/chef/checkout', { mode: 'piece' });
    if (result.ok) {
      alert('结算成功！\n订单号：' + result.order_no + '\n金额：¥' + Number(result.total).toFixed(2));
      location.reload();
    } else showToast(result.error, 'error');
  });

  byId('pieceDishCount').textContent = pieceDishes.length;
  renderPieceCart(pieceCart);
}

/* ---------------- 整盘称重 ---------------- */
var weighCart = window.INITIAL_WEIGH_CART || { items: [], total: 0, total_g: 0, rate: WEIGH_RATE };
var weighDishes = window.WEIGH_DISHES || [];

function renderWeighCart(data) {
  weighCart = data;
  var box = byId('weighCartItems');
  if (!box) return;
  WEIGH_RATE = Number(data.rate || WEIGH_RATE);
  box.innerHTML = '';
  (data.items || []).forEach(function (item) {
    var row = document.createElement('div');
    row.className = 'cart-item';
    row.innerHTML =
      '<img class="cart-thumb" src="' + escapeHtml(item.image_url || BLANK_IMG) + '" alt="">' +
      '<div class="cart-main"><span class="ci-name">' + escapeHtml(item.name) + '</span>' +
      '<span class="ci-meta">配比 ' + fmt(item.comp_qty, 0) + 'g · 分摊 ' + fmt(item.qty, 0) +
      'g · ¥' + Number(item.line_total || 0).toFixed(2) + '</span></div>' +
      '<div class="qty-control">' +
        '<button type="button" data-act="minus" data-id="' + item.dish_id + '">−</button>' +
        '<span>' + fmt(item.comp_qty, 0) + 'g</span>' +
        '<button type="button" data-act="plus" data-id="' + item.dish_id + '">＋</button>' +
      '</div>';
    box.appendChild(row);
  });

  byId('weighCartEmpty').style.display = (data.items || []).length ? 'none' : 'block';
  byId('weighComposition').textContent = (data.items || []).length
    ? '配比重合计 ' + fmt(data.composition, 0) + 'g，系统按此比例分摊整盘 ' + fmt(data.total_g, 0) + 'g'
    : '';
  byId('weighNutrition').innerHTML = (data.items || []).length
    ? nutritionBars(nutritionTotals(data.items)) : '';
  byId('weighCount').textContent = fmt(data.total_g, 0) + ' g';
  byId('weighTotal').textContent = '¥' + Number(data.total || 0).toFixed(2);
  byId('weighTotalSide').textContent = '¥' + Number(data.total || 0).toFixed(2);
  byId('weighFormula').textContent = fmt(data.total_g, 0) + 'g × ¥' + Number(data.rate).toFixed(2) + '/g';
  byId('weighRate').textContent = '¥' + Number(data.rate).toFixed(2) + '/g';
  byId('weighInput').value = data.total_g || '';
}

async function setWeighTotal(value) {
  var total = Number(value);
  if (!total || total <= 0) return showToast('请输入正确的整盘重量', 'error');
  var result = await apiPost('/chef/weigh/set', { total_g: total });
  if (result.ok) renderWeighCart(result); else showToast(result.error, 'error');
}

function initWeight() {
  byId('weighDishGrid').addEventListener('click', async function (e) {
    var btn = e.target.closest('button[data-add]');
    if (!btn) return;
    var id = Number(btn.getAttribute('data-add'));
    var dish = findDish(weighDishes, id);
    var comp = dish ? Number(dish.default_qty || 100) : 100;
    var result = await apiPost('/chef/cart/add', { dish_id: id, qty: comp, mode: 'weight' });
    if (result.ok) {
      renderWeighCart(result);
      showToast('已加入「' + (dish ? dish.name : '菜品') + '」配比', 'success');
    } else showToast(result.error, 'error');
  });

  byId('weighCartItems').addEventListener('click', async function (e) {
    var btn = e.target.closest('button[data-act]');
    if (!btn) return;
    var id = Number(btn.getAttribute('data-id'));
    var item = (weighCart.items || []).find(function (i) { return Number(i.dish_id) === id; });
    if (!item) return;
    var qty = btn.getAttribute('data-act') === 'minus'
      ? Number(item.comp_qty) - 50 : Number(item.comp_qty) + 50;
    var result = await apiPost('/chef/cart/update', { dish_id: id, qty: qty, mode: 'weight' });
    if (result.ok) renderWeighCart(result); else showToast(result.error, 'error');
  });

  byId('weighPresets').addEventListener('click', function (e) {
    var chip = e.target.closest('[data-weight]');
    if (!chip) return;
    byId('weighInput').value = chip.getAttribute('data-weight');
    setWeighTotal(chip.getAttribute('data-weight'));
  });
  byId('weighInput').addEventListener('change', function () { setWeighTotal(this.value); });

  byId('weighClearBtn').addEventListener('click', async function () {
    var result = await apiPost('/chef/cart/clear', { mode: 'weight' });
    if (result.ok) { renderWeighCart(result); showToast('称重托盘已清空', 'success'); }
  });

  byId('weighCheckoutBtn').addEventListener('click', async function () {
    if (!(weighCart.items || []).length) return showToast('请先选择参与称重的菜品', 'error');
    if (!weighCart.total_g) return showToast('请填写整盘称重重量', 'error');
    if (!confirm('确认整盘称重结算？\n重量：' + fmt(weighCart.total_g, 0) + 'g\n金额：¥' +
      Number(weighCart.total).toFixed(2))) return;
    var result = await apiPost('/chef/checkout', { mode: 'weight' });
    if (result.ok) {
      alert('称重结算成功！\n订单号：' + result.order_no + '\n金额：¥' + Number(result.total).toFixed(2));
      location.reload();
    } else showToast(result.error, 'error');
  });

  byId('weighRefreshBtn').addEventListener('click', async function () {
    var result = await apiGet('/api/catalog');
    if (!result.ok) return showToast(result.error, 'error');
    showToast('克单价与菜单已同步：' + result.updated_at, 'success');
    setTimeout(function () { location.reload(); }, 400);
  });

  renderWeighCart(weighCart);
}

/* ---------------- 菜单同步 ---------------- */
function initMenuSync() {
  var btn = byId('refreshCatalogBtn');
  if (!btn) return;
  btn.addEventListener('click', async function () {
    var result = await apiGet('/api/catalog');
    if (!result.ok) return showToast(result.error, 'error');
    showToast('菜单已同步：' + result.updated_at, 'success');
    setTimeout(function () { location.reload(); }, 400);
  });
}

if (CHEF_PAGE === 'pieces') initPieces();
if (CHEF_PAGE === 'weight') initWeight();
if (CHEF_PAGE === 'menu') initMenuSync();
