/* 管理员后台交互：智能建菜、营养中心、每日菜单、菜品与分类管理 */
var NUT_KEYS = ['calories', 'protein', 'fat', 'carbs', 'fiber', 'sodium', 'vitamin', 'mineral'];
var NUT_IDS = {
  calories: 'nutCalories', protein: 'nutProtein', fat: 'nutFat', carbs: 'nutCarbs',
  fiber: 'nutFiber', sodium: 'nutSodium', vitamin: 'nutVitamin', mineral: 'nutMineral'
};

function setSuggestion(s) {
  if (s.category_id) document.getElementById('dishCat').value = s.category_id;
  document.getElementById('dishType').value = s.dish_type;
  document.getElementById('dishTaste').value = s.taste;
  document.getElementById('dishTags').value = s.tags;
  document.getElementById('dishDesc').value = s.description;
  document.getElementById('priceMode').value = s.price_mode;
  document.getElementById('unitLabel').value = s.unit_label;
  document.getElementById('defaultQty').value = s.default_qty;
  NUT_KEYS.forEach(function (key) {
    var el = document.getElementById(NUT_IDS[key]);
    if (el && s.nutrition[key] != null) el.value = s.nutrition[key];
  });

  var preview = document.getElementById('smartPreview');
  preview.classList.add('has-result');
  document.getElementById('smartImg').src = '/admin/sample-preview?name=' + encodeURIComponent(s.name) + '&t=' + Date.now();
  document.getElementById('smartName').textContent = s.name;
  document.getElementById('smartDesc').textContent = s.description;
  document.getElementById('smartConfidence').textContent = '置信度 ' + s.confidence + '%';
  var chips = [
    s.category_name, s.dish_type, s.taste + '口',
    '营养分 ' + s.nutrition.health_score
  ].concat(s.tags ? s.tags.split('、').slice(0, 2) : []);
  document.getElementById('smartChips').innerHTML = chips.map(function (c) {
    return '<span class="tag tag-blue">' + escapeHtml(c) + '</span>';
  }).join('');
  document.getElementById('smartNutrition').innerHTML =
    '热量 <b>' + fmt(s.nutrition.calories, 0) + '</b> kcal · 蛋白质 <b>' + fmt(s.nutrition.protein) +
    '</b> g · 脂肪 <b>' + fmt(s.nutrition.fat) + '</b> g · 碳水 <b>' + fmt(s.nutrition.carbs) + '</b> g';
}

document.getElementById('suggestBtn').addEventListener('click', async function () {
  var name = document.getElementById('dishName').value.trim();
  if (!name) return showToast('请先输入菜品名称', 'error');
  var result = await apiPost('/admin/dish/suggest', { name: name });
  if (!result.ok) return showToast(result.error, 'error');
  setSuggestion(result.suggestion);
  showToast('智能识别完成，请确认后提交', 'success');
});

document.getElementById('priceMode').addEventListener('change', function () {
  var weight = this.value === 'weight';
  document.getElementById('unitLabel').value = weight ? 'g' : '份';
  document.getElementById('defaultQty').value = weight ? '100' : '1';
});

document.getElementById('categoryForm').addEventListener('submit', async function (e) {
  e.preventDefault();
  var name = document.getElementById('catName').value.trim();
  if (!name) return showToast('请输入分类名称', 'error');
  var result = await apiPost('/admin/category/add', { name: name });
  handleResult(result, function () {
    document.getElementById('catName').value = '';
    setTimeout(function () { location.reload(); }, 450);
  });
});

document.addEventListener('click', async function (e) {
  var btn = e.target.closest('.delete-category');
  if (!btn) return;
  var count = Number(btn.dataset.count || 0);
  if (count > 0) return showToast('请先删除「' + btn.dataset.name + '」下的菜品', 'error');
  if (!confirm('确定删除分类「' + btn.dataset.name + '」吗？')) return;
  var result = await apiPost('/admin/category/' + btn.dataset.id + '/delete', {});
  handleResult(result, function () { setTimeout(function () { location.reload(); }, 400); });
});

document.getElementById('dishForm').addEventListener('submit', async function (e) {
  e.preventDefault();
  var result = await apiForm('/admin/dish/add', new FormData(e.target));
  handleResult(result, function () { setTimeout(function () { location.reload(); }, 600); });
});

document.addEventListener('click', async function (e) {
  var btn = e.target.closest('.delete-dish');
  if (!btn) return;
  if (!confirm('确定删除菜品「' + btn.dataset.name + '」吗？今日菜单与厨师端会同步移除。')) return;
  var result = await apiPost('/admin/dish/' + btn.dataset.id + '/delete', {});
  handleResult(result, function () { setTimeout(function () { location.reload(); }, 400); });
});

var currentEditDish = null;

document.addEventListener('click', function (e) {
  var btn = e.target.closest('.edit-dish');
  if (!btn) return;
  var d = JSON.parse(btn.dataset.dish);
  currentEditDish = d;
  document.getElementById('editId').value = d.id;
  document.getElementById('editName').value = d.name;
  document.getElementById('editCat').value = d.category_id;
  document.getElementById('editType').value = d.dish_type;
  document.getElementById('editTaste').value = d.taste;
  document.getElementById('editPrice').value = d.price;
  document.getElementById('editStock').value = d.stock;
  document.getElementById('editMode').value = d.price_mode;
  document.getElementById('editUnit').value = d.unit_label;
  document.getElementById('editDefaultQty').value = d.default_qty;
  document.getElementById('editTags').value = d.tags || '';
  document.getElementById('editDesc').value = d.description || '';
  document.getElementById('editModal').hidden = false;
});

document.getElementById('editForm').addEventListener('submit', async function (e) {
  e.preventDefault();
  var data = {
    name: document.getElementById('editName').value,
    category_id: document.getElementById('editCat').value,
    dish_type: document.getElementById('editType').value,
    taste: document.getElementById('editTaste').value,
    price: document.getElementById('editPrice').value,
    stock: document.getElementById('editStock').value,
    price_mode: document.getElementById('editMode').value,
    unit_label: document.getElementById('editUnit').value,
    default_qty: document.getElementById('editDefaultQty').value,
    tags: document.getElementById('editTags').value,
    description: document.getElementById('editDesc').value
  };
  if (currentEditDish) NUT_KEYS.forEach(function (key) { data[key] = currentEditDish[key]; });
  var result = await apiPost('/admin/dish/' + document.getElementById('editId').value + '/update', data);
  handleResult(result, function () { setTimeout(function () { location.reload(); }, 450); });
});

document.addEventListener('click', function (e) {
  var btn = e.target.closest('.edit-nutrition');
  if (!btn) return;
  var d = JSON.parse(btn.dataset.dish);
  document.getElementById('nutEditId').value = d.id;
  document.getElementById('nutritionTitle').textContent = '编辑「' + d.name + '」的营养数据';
  NUT_KEYS.forEach(function (key) {
    document.getElementById('nutEdit' + key.charAt(0).toUpperCase() + key.slice(1)).value = d[key];
  });
  document.getElementById('nutritionModal').hidden = false;
});

document.getElementById('nutritionForm').addEventListener('submit', async function (e) {
  e.preventDefault();
  var data = {};
  NUT_KEYS.forEach(function (key) {
    data[key] = document.getElementById('nutEdit' + key.charAt(0).toUpperCase() + key.slice(1)).value;
  });
  var result = await apiPost('/admin/dish/' + document.getElementById('nutEditId').value + '/nutrition', data);
  handleResult(result, function () { setTimeout(function () { location.reload(); }, 450); });
});

document.addEventListener('click', function (e) {
  var close = e.target.closest('[data-close]');
  if (!close) return;
  document.getElementById(close.dataset.close).hidden = true;
});

function renderMenu(menu) {
  if (!menu) return;
  document.getElementById('menuNote').textContent = menu.note || '';
  document.getElementById('menuTotals').innerHTML =
    '<span>总热量 <b>' + fmt(menu.totals.calories, 0) + '</b> kcal</span>' +
    '<span>蛋白质 <b>' + fmt(menu.totals.protein) + '</b> g</span>' +
    '<span>脂肪 <b>' + fmt(menu.totals.fat) + '</b> g</span>' +
    '<span>碳水 <b>' + fmt(menu.totals.carbs) + '</b> g</span>' +
    '<span class="tag tag-blue">' + menu.meat_count + ' 荤 · ' + menu.veg_count + ' 素</span>';
  var html = ['荤菜', '素菜'].map(function (type) {
    var items = (menu.items || []).filter(function (i) { return i.menu_type === type; });
    return '<div class="menu-col"><div class="menu-col-head"><span class="dot ' +
      (type === '荤菜' ? 'meat' : 'veg') + '"></span>' + type + ' <small>' + items.length +
      '</small></div><div class="menu-col-list">' + items.map(function (i) {
        return '<div class="menu-item"><img src="' + escapeHtml(i.image_path || '') + '" alt="">' +
          '<div><strong>' + escapeHtml(i.name) + '</strong><span>' + escapeHtml(i.taste) + ' · ' +
          fmt(i.calories, 0) + ' kcal</span></div><span class="menu-price">¥' +
          Number(i.price).toFixed(2) + '/' + escapeHtml(i.unit_label) + '</span></div>';
      }).join('') + '</div></div>';
  }).join('');
  document.getElementById('todayMenu').innerHTML = html;
}

document.getElementById('generateMenuBtn').addEventListener('click', async function () {
  var btn = this;
  btn.disabled = true;
  btn.textContent = '正在生成…';
  var result = await apiPost('/admin/menu/generate', {});
  btn.disabled = false;
  btn.textContent = '✦ 一键智能生成';
  if (!result.ok) return showToast(result.error, 'error');
  renderMenu(result.menu);
  showToast(result.analysis, 'success');
});

/* 整盘称重统一克单价 */
document.getElementById('saveWeighRateBtn').addEventListener('click', async function () {
  var rate = Number(document.getElementById('weighRateInput').value);
  if (!(rate > 0)) return showToast('请输入大于 0 的克单价', 'error');
  var result = await apiPost('/admin/weigh-rate', { rate: rate });
  if (result.ok) showToast(result.message, 'success'); else showToast(result.error, 'error');
});
