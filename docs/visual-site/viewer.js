document.querySelectorAll('button[data-animation]').forEach(button=>{
  button.addEventListener('click',()=>{
    const box=button.parentElement;
    const existing=box.querySelector('img');
    if(existing){existing.remove();box.classList.remove('playing');button.textContent='애니메이션 재생';button.setAttribute('aria-pressed','false');return;}
    const img=document.createElement('img');
    const name=button.dataset.animation;
    if(!['retrieval','cache'].includes(name))return;
    img.alt=name==='retrieval'?'Bigram과 BM25 비교 애니메이션':'공통 분석 캐시 비교 애니메이션';
    img.src='assets/'+name+'.gif';
    box.prepend(img);box.classList.add('playing');button.textContent='재생 중지';button.setAttribute('aria-pressed','true');
  });
});
