'use strict';
const $ = id => document.getElementById(id);
let settings;
const sample = {
  game: 'https://steampy.com/cdkDetail?name=cn&gameId=849764536545185792',
  title: '人中之龙８外传 Pirates in Hawaii',
  alerts: [33,32]
};

function appendRow(game = {}) {
  const row = $('row').content.firstElementChild.cloneNode(true);
  row.querySelector('.url').value = game.game || '';
  row.querySelector('.name').value = game.title || '';
  row.querySelector('.levels').value = (game.alerts || []).join(', ');
  row.querySelector('.remove').onclick = () => {
    row.remove();
    if (!$('rows').childElementCount) appendRow();
  };
  $('rows').appendChild(row);
}
function toggleMail() {
  const off = !$('notify').checked;
  $('email').disabled = $('email').hidden = $('mail-hint').hidden = off;
}
function busy(value) {
  $('save').disabled = $('run').disabled = value;
}
async function loadSettings() {
  const response = await fetch('/api/settings');
  settings = await response.json();
  const list = settings.watchlist.games;
  if (list.length) {
    $('heading').textContent = '监测设置';
    $('back').hidden = false;
    list.forEach(appendRow);
  } else appendRow();
  $('interval').value = settings.watchlist.interval;
  if (settings.configured) $('token').placeholder = '已连接 · 留空使用本次登录';
  $('address').value = settings.email.address;
  $('to').value = settings.email.to;
  $('notify').checked = settings.email.enabled;
  if (settings.email.enabled) $('password').placeholder = '已设置 · 留空沿用';
  toggleMail();
  busy(false);
}
$('add').onclick = () => {
  appendRow();
  $('rows').lastElementChild.querySelector('.url').focus();
};
$('example').onclick = () => {
  const current = $('rows').lastElementChild;
  if (current && [...current.querySelectorAll('input')].every(el => !el.value)) current.remove();
  appendRow(sample);
  $('example').hidden = true;
};
$('notify').onchange = toggleMail;
$('setup').oninput = () => { $('message').textContent = ''; };
$('setup').onsubmit = async e => {
  e.preventDefault();
  const start = e.submitter !== $('save');
  const games = [...document.querySelectorAll('.entry')].map(row => ({
    game: row.querySelector('.url').value.trim(),
    title: row.querySelector('.name').value.trim(),
    alerts: row.querySelector('.levels').value.split(/[,，、\s]+/).filter(Boolean)
  }));
  const email = $('notify').checked ? {
    enabled: true, address: $('address').value, password: $('password').value, to: $('to').value
  } : {enabled: false};
  busy(true);
  $('message').textContent = '正在保存…';
  try {
    const response = await fetch('/api/settings', {
      method: 'POST',headers: {'Content-Type':'application/json','X-CSRF':settings.csrf},
      body: JSON.stringify({watchlist:{games,interval:Number($('interval').value)},email,start,token:$('token').value})
    });
    const data = await response.json();
    if (!response.ok) throw Error(data.error || '保存失败');
    $('password').value = $('token').value = '';
    location.replace('/');
  } catch (err) {
    $('message').textContent = err.message;
    busy(false);
  }
};
$('quit').onclick = async () => {
  if (!settings || !confirm('退出后将停止全部采集，确定退出？')) return;
  const result = await fetch('/api/quit',{method:'POST',headers:{'X-CSRF':settings.csrf}});
  if (result.ok) document.querySelector('main').textContent = '程序已退出，可以关闭此页面。';
};
loadSettings().catch(()=>{$('message').textContent='无法读取设置，请重新打开程序。';});
