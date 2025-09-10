document.getElementById('year') && (document.getElementById('year').textContent = new Date().getFullYear());

const mobileBtn = document.getElementById('mobileMenuBtn');
if (mobileBtn){
  mobileBtn.addEventListener('click', ()=>{
    const m = document.getElementById('mobileMenu');
    if (m) m.classList.toggle('hidden');
  });
}

const chatBtn = document.getElementById('chatNowBtn');
if (chatBtn){
  chatBtn.addEventListener('click', (e)=>{
    e.preventDefault();
    if (window.$crisp){ window.$crisp.push(["do", "chat:open"]); }
  });
}

