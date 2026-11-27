const animations = {
  retrieval: { title: '관련어 확장과 BM25', alt: 'Bigram과 BM25 비교 애니메이션' },
  cache: { title: '공통 분석 캐싱', alt: '공통 분석 캐시 비교 애니메이션' },
};
function makeImage(name) {
  if (!Object.hasOwn(animations, name)) return null;
  const img = document.createElement('img');
  img.alt = animations[name].alt;
  img.src = 'assets/' + name + '.gif';
  return img;
}
function stopInline(button) {
  const box = button.parentElement;
  box.querySelector('img')?.remove();
  box.classList.remove('playing');
  button.textContent = '애니메이션 재생';
  button.setAttribute('aria-pressed', 'false');
}
const inlineButtons = [...document.querySelectorAll('button[data-animation]')];
inlineButtons.forEach(button => {
  button.addEventListener('click', () => {
    const box = button.parentElement;
    if (box.querySelector('img')) { stopInline(button); return; }
    const img = makeImage(button.dataset.animation);
    if (!img) return;
    img.addEventListener('error', () => stopInline(button), { once: true });
    box.prepend(img);
    box.classList.add('playing');
    button.textContent = '재생 중지';
    button.setAttribute('aria-pressed', 'true');
  });
});
const dialog = document.getElementById('animation-dialog');
const stage = document.getElementById('animation-stage');
const title = document.getElementById('animation-title');
let opener = null;
document.querySelectorAll('button[data-expand]').forEach(button => {
  button.addEventListener('click', () => {
    const name = button.dataset.expand;
    const img = makeImage(name);
    if (!img || dialog.open) return;
    inlineButtons.forEach(stopInline);
    opener = button;
    title.textContent = animations[name].title;
    img.addEventListener('error', () => {
      if (!stage.contains(img)) return;
      const message = document.createElement('p');
      message.setAttribute('role', 'alert');
      message.textContent = '영상을 불러오지 못했습니다. 닫은 뒤 다시 시도해 주세요.';
      stage.replaceChildren(message);
    }, { once: true });
    stage.replaceChildren(img);
    dialog.showModal();
  });
});
document.getElementById('animation-close').addEventListener('click', () => dialog.close());
dialog.addEventListener('click', event => { if (event.target === dialog) {
  const rect = dialog.getBoundingClientRect();
  if (event.clientX < rect.left || event.clientX > rect.right || event.clientY < rect.top || event.clientY > rect.bottom) dialog.close();
}});
dialog.addEventListener('close', () => {
  stage.replaceChildren();
  opener?.focus();
  opener = null;
});
