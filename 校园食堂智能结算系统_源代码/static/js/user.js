/* 用户端交互：每日菜单、智能推荐、智能搭配与营养计算 */
var dishesState = window.DISHES || [];
var plateItems = [];
var currentGoal = '减脂';
var currentTaste = '不限';

function findDish(id) {
  return dishesState.find(function (d) { return Number(d.id) === Number(id); });
}

function renderMenu(menu) {
  if (!menu) return;
  document.getElementById('userMenuTotals').innerHTML =
    '<span>总热量 <b>' + fmt(menu.totals.calories, 0) + '</b> kcal</span>' +
    '<span>蛋白质 <b>' + fmt(menu.totals.protein) + '</b> g</span>' +
    '<span>脂肪 <b>' + fmt(menu.totals.fat) + '</b> g</span>' +
    '<span class="tag tag-blue">' + menu.meat_count + ' 荤 · ' + menu.veg_count + ' 素</span>';
  document.getElementById('userMenuGrid').innerHTML = ['荤菜', '素菜'].map(function (type) {
    var items = (menu.items || []).filter(function (i) { return i.menu_type === type; });
    return '<div class="menu-col"><div class="menu-col-head"><span class="dot ' +
      (type === '荤菜' ? 'meat' : 'veg') + '"></span>' + (type === '荤菜' ? '推荐荤菜' : '推荐素菜') +
      '</div><div class="menu-col-list">' + items.map(function (i) {
        return '<div class="menu-item"><img src="' + escapeHtml(i.image_path || '') + '" alt="">' +
          '<div><strong>' + escapeHtml(i.name) + '</strong><span>' + escapeHtml(i.taste) + ' · ' +
          fmt(i.calories, 0) + ' kcal · 蛋白 ' + fmt(i.protein) + 'g</span></div>' +
          '<span class="menu-price">¥' + Number(i.price).toFixed(2) + '/' + escapeHtml(i.unit_label) + '</span></div>';
      }).join('') + '</div></div>';
  }).join('');
}

async function loadRecommend() {
  var result = await apiPost('/user/recommend', { goal: currentGoal, taste: currentTaste, limit: 6 });
  if (!result.ok) return showToast(result.error, 'error');
  document.getElementById('recommendSummary').innerHTML =
    '<b>' + escapeHtml(result.goal) + '</b> · ' + escapeHtml(result.goal_description) +
    (result.taste !== '不限' ? ' · 口味偏好：' + escapeHtml(result.taste) : '');
  document.getElementById('recommendGrid').innerHTML = result.items.map(function (item) {
    return '<div class="recommend-card"><div class="recommend-img"><img src="' +
      escapeHtml(item.image_url || '') + '" alt=""><span class="match-badge">匹配 ' +
      fmt(item.match, 0) + '</span></div><div class="recommend-body"><h4>' + escapeHtml(item.name) +
      '</h4><div class="tag-row"><span class="tag tag-gray">' + escapeHtml(item.category_name) +
      '</span><span class="tag tag-blue">' + escapeHtml(item.dish_type) + '</span><span class="tag tag-green">' +
      escapeHtml(item.taste) + '</span></div><p class="recommend-reason">' + escapeHtml(item.reason) +
      '</p><div class="nut-mini">' + nutritionHtml(item) + '</div><div class="recommend-foot"><b>¥' +
      Number(item.price).toFixed(2) + '/' + escapeHtml(item.unit_label) + '</b><button class="btn btn-ghost btn-xs" data-add="' +
      item.id + '">加入餐盘</button></div></div></div>';
  }).join('');
  document.querySelectorAll('[data-add]').forEach(function (btn) {
    btn.addEventListener('click', function () {
      var dish = findDish(btn.dataset.add);
      if (!dish) return;
      plateItems.push({ dish_id: dish.id, qty: dish.price_mode === 'weight' ? (dish.default_qty || 100) : 1 });
      refreshPlate();
      document.getElementById('calculator').scrollIntoView({ behavior: 'smooth' });
    });
  });
}

document.getElementById('goalChips').addEventListener('click', function (e) {
  var chip = e.target.closest('[data-goal]');
  if (!chip) return;
  currentGoal = chip.dataset.goal;
  this.querySelectorAll('.chip').forEach(function (c) { c.classList.toggle('active', c === chip); });
  loadRecommend();
});

document.getElementById('tasteChips').addEventListener('click', function (e) {
  var chip = e.target.closest('[data-taste]');
  if (!chip) return;
  currentTaste = chip.dataset.taste;
  this.querySelectorAll('.chip').forEach(function (c) { c.classList.toggle('active', c === chip); });
  loadRecommend();
});

document.getElementById('pairBtn').addEventListener('click', async function () {
  var btn = this;
  btn.disabled = true;
  btn.textContent = '正在搭配…';
  var result = await apiPost('/user/meal', {
    goal: document.getElementById('pairGoal').value,
    meat_count: Number(document.getElementById('pairMeat').value),
    veg_count: Number(document.getElementById('pairVeg').value),
    staple_count: Number(document.getElementById('pairStaple').value)
  });
  btn.disabled = false;
  btn.textContent = '✦ 生成智能搭配';
  if (!result.ok) return showToast(result.error, 'error');
  document.getElementById('pairGoalLabel').textContent = result.goal + '搭配';
  document.getElementById('pairAnalysis').textContent = result.analysis;
  document.getElementById('pairTotals').innerHTML = nutritionBars(result.totals);
  document.getElementById('pairItems').innerHTML = result.items.map(function (item) {
    return '<div class="pair-item"><img src="' + escapeHtml(item.image_url || '') + '" alt="">' +
      '<div><strong>' + escapeHtml(item.name) + '</strong><span>' + escapeHtml(item.dish_type) +
      ' · ' + fmt(item.nutrition.calories, 0) + ' kcal</span></div><span class="tag tag-blue">' +
      fmt(item.nutrition.protein) + 'g 蛋白</span></div>';
  }).join('');
  showToast('已按' + result.goal + '目标生成搭配', 'success');
});

document.querySelectorAll('.preset-btn').forEach(function (btn) {
  btn.addEventListener('click', function () {
    document.getElementById('pairGoal').value = btn.dataset.goal;
    document.getElementById('pairMeat').value = btn.dataset.meat;
    document.getElementById('pairVeg').value = btn.dataset.veg;
    document.getElementById('pairStaple').value = btn.dataset.staple;
    document.getElementById('pairBtn').click();
  });
});

function updateCalcInfo() {
  var dish = findDish(document.getElementById('calcDish').value);
  if (!dish) return;
  var weight = dish.price_mode === 'weight';
  document.getElementById('calcUnit').textContent = dish.unit_label || (weight ? 'g' : '份');
  var qty = document.getElementById('calcQty');
  qty.step = weight ? '10' : '1';
  qty.value = dish.default_qty || (weight ? 100 : 1);
  document.getElementById('calcInfo').innerHTML = nutritionHtml(dish) +
    '<span class="muted">' + (weight ? '营养按每 100g 计' : '营养按每份计') + '</span>';
}
document.getElementById('calcDish').addEventListener('change', updateCalcInfo);

async function refreshPlate() {
  if (!plateItems.length) {
    document.getElementById('plateItems').innerHTML = '<div class="empty">还没有添加菜品</div>';
    document.getElementById('plateTotals').innerHTML = '';
    document.getElementById('platePrice').textContent = '预估金额 ¥0.00';
    return;
  }
  var result = await apiPost('/user/calculate', { items: plateItems });
  if (!result.ok) return showToast(result.error, 'error');
  document.getElementById('plateItems').innerHTML = result.lines.map(function (line, idx) {
    return '<div class="plate-item"><img src="' + escapeHtml(line.image_url || '') + '" alt="">' +
      '<div><strong>' + escapeHtml(line.name) + '</strong><span>' + fmt(line.qty, 0) + ' ' +
      escapeHtml(line.unit_label) + ' · ' + fmt(line.nutrition.calories, 0) + ' kcal</span></div>' +
      '<b>¥' + Number(line.subtotal).toFixed(2) + '</b>' +
      '<button class="icon-btn plate-remove" data-index="' + idx + '">×</button></div>';
  }).join('');
  document.getElementById('plateTotals').innerHTML = nutritionBars(result.nutrition);
  document.getElementById('platePrice').textContent = '预估金额 ¥' + Number(result.total_price).toFixed(2);
  document.querySelectorAll('.plate-remove').forEach(function (btn) {
    btn.addEventListener('click', function () {
      plateItems.splice(Number(btn.dataset.index), 1);
      refreshPlate();
    });
  });
}

document.getElementById('calcAddBtn').addEventListener('click', async function () {
  var dishId = Number(document.getElementById('calcDish').value);
  var qty = Number(document.getElementById('calcQty').value);
  if (!dishId || qty <= 0) return showToast('请选择菜品并填写正确数量', 'error');
  plateItems.push({ dish_id: dishId, qty: qty });
  await refreshPlate();
  showToast('已加入营养计算餐盘', 'success');
});

document.getElementById('calcClearBtn').addEventListener('click', function () {
  plateItems = [];
  refreshPlate();
});

document.getElementById('userRefreshBtn').addEventListener('click', async function () {
  var result = await apiGet('/api/catalog');
  if (!result.ok) return showToast(result.error, 'error');
  dishesState = result.dishes;
  renderMenu(result.menu);
  var select = document.getElementById('calcDish');
  var selected = select.value;
  select.innerHTML = dishesState.map(function (d) {
    return '<option value="' + d.id + '">' + escapeHtml(d.name) + '（¥' +
      Number(d.price).toFixed(2) + '/' + escapeHtml(d.unit_label || '份') + '）</option>';
  }).join('');
  if (selected) select.value = selected;
  updateCalcInfo();
  loadRecommend();
  showToast('菜单已同步：' + result.updated_at, 'success');
});

renderMenu(window.MENU);
loadRecommend();
updateCalcInfo();
refreshPlate();
