const menu = document.querySelector('#menu');
const sidebar = document.querySelector('#sidebar');
const guides = [...document.querySelectorAll('#guides article')];
const links = [...sidebar.querySelectorAll('a')];
const tabs = document.querySelector('.tabs');

function setMenu(open) {
  sidebar.classList.toggle('open', open);
  menu.setAttribute('aria-expanded', String(open));
}

menu.addEventListener('click', () => setMenu(!sidebar.classList.contains('open')));
document.addEventListener('click', event => {
  if (!menu.contains(event.target) && !sidebar.contains(event.target)) setMenu(false);
});
document.addEventListener('keydown', event => {
  if (event.key === 'Escape' && sidebar.classList.contains('open')) {
    setMenu(false);
    menu.focus();
  }
});

function selectGuide(id) {
  for (const guide of guides) {
    guide.hidden = guide.id !== id;
    guide.button.setAttribute('aria-pressed', String(!guide.hidden));
  }
}

for (const guide of guides) {
  const button = document.createElement('button');
  button.type = 'button';
  button.textContent = guide.querySelector('h3').textContent;
  button.setAttribute('aria-controls', guide.id);
  button.addEventListener('click', () => {
    selectGuide(guide.id);
    history.replaceState(null, '', '#' + guide.id);
    updateNavigation();
  });
  tabs.append(button);
  guide.button = button;
}

function readHash() {
  const id = location.hash.slice(1);
  if (guides.some(guide => guide.id === id)) selectGuide(id);
}

selectGuide('codex');
readHash();
window.addEventListener('hashchange', readHash);
for (const link of links) {
  link.addEventListener('click', () => {
    const id = link.hash.slice(1);
    if (guides.some(guide => guide.id === id)) selectGuide(id);
    setMenu(false);
  });
}

const sections = [...document.querySelectorAll('main section')];
function updateNavigation() {
  const offset = parseFloat(getComputedStyle(document.documentElement).scrollPaddingTop) + 10;
  let current = sections[0].id;
  for (const section of sections) {
    if (section.getBoundingClientRect().top <= offset) current = section.id;
  }
  if (current === 'connect' && tabs.getBoundingClientRect().top <= offset) {
    current = guides.find(guide => !guide.hidden).id;
  }
  if (window.innerHeight + scrollY >= document.documentElement.scrollHeight - 2) {
    current = sections.at(-1).id;
  }
  for (const link of links) {
    const active = link.hash === '#' + current;
    link.classList.toggle('active', active);
    if (active) link.setAttribute('aria-current', 'location');
    else link.removeAttribute('aria-current');
  }
}
window.addEventListener('scroll', updateNavigation, {passive: true});
window.addEventListener('resize', updateNavigation);
updateNavigation();

for (const block of document.querySelectorAll('.block')) {
  const button = document.createElement('button');
  button.type = 'button';
  button.className = 'copy';
  button.textContent = 'Copy';
  button.setAttribute('aria-live', 'polite');
  button.addEventListener('click', async () => {
    const code = block.querySelector('code');
    try {
      await navigator.clipboard.writeText(code.textContent);
      button.textContent = 'Copied';
    } catch {
      const range = document.createRange();
      range.selectNodeContents(code);
      const selection = window.getSelection();
      selection.removeAllRanges();
      selection.addRange(range);
      button.textContent = 'Selected';
    }
    clearTimeout(button.reset);
    button.reset = setTimeout(() => { button.textContent = 'Copy'; }, 1800);
  });
  block.querySelector('.label').append(button);
}

const canvas = document.querySelector('#field');
const ctx = canvas.getContext('2d');

function drawField() {
  const {width, height} = canvas.getBoundingClientRect();
  const scale = Math.min(window.devicePixelRatio || 1, 2);
  canvas.width = width * scale;
  canvas.height = height * scale;
  ctx.scale(scale, scale);
  ctx.translate(width / 2, height / 2);
  const unit = Math.min(width / 360, height / 320);
  ctx.scale(unit, unit);
  const radius = Math.max(width, height) / unit;
  ctx.fillStyle = '#9b98df66';
  for (let x = -radius; x <= radius; x += 16) {
    for (let y = -radius; y <= radius; y += 16) {
      ctx.fillRect(x, y, 1.5, 1.5);
    }
  }
  ctx.rotate(-0.15);
  for (let layer = 0; layer < 3; layer++) {
    ctx.save();
    ctx.translate(0, 61 - 62 * layer);
    ctx.transform(1, 0.26, -0.74, 0.52, 0, 0);
    const fill = ctx.createLinearGradient(-115, -80, 110, 82);
    fill.addColorStop(0, ['#6153db', '#ab9ef9', '#ffffff'][layer]);
    fill.addColorStop(1, ['#4134ad', '#8273ee', '#e6e5ff'][layer]);
    ctx.fillStyle = fill;
    ctx.shadowColor = '#37318235';
    ctx.shadowBlur = 16;
    ctx.shadowOffsetY = 9;
    ctx.beginPath();
    ctx.roundRect(-111, -82, 222, 164, 15);
    ctx.fill();
    ctx.shadowColor = 'transparent';
    ctx.strokeStyle = '#ffffffab';
    ctx.lineWidth = 2;
    ctx.stroke();
    if (layer === 2) {
      for (let row = 0; row < 7; row++) {
        const y = -57 + 17 * row;
        ctx.fillStyle = row === 3 ? '#ff824b' : '#9186df';
        ctx.beginPath();
        ctx.roundRect(-84, y, [90, 158, 130, 170, 140, 157, 83][row], 7, 3.5);
        ctx.fill();
      }
    }
    ctx.restore();
  }
  ctx.beginPath();
  ctx.arc(40, -41, 58, 0, 2 * Math.PI);
  ctx.fillStyle = '#ffffff44';
  ctx.fill();
  ctx.lineWidth = 9;
  ctx.strokeStyle = '#36247d';
  ctx.stroke();
  ctx.beginPath();
  ctx.moveTo(81, 0);
  ctx.lineTo(129, 48);
  ctx.lineCap = 'round';
  ctx.lineWidth = 15;
  ctx.stroke();
  ctx.beginPath();
  ctx.arc(40, -41, 50, Math.PI * 1.05, Math.PI * 1.55);
  ctx.strokeStyle = 'white';
  ctx.lineWidth = 3;
  ctx.stroke();
}
new ResizeObserver(drawField).observe(canvas);
