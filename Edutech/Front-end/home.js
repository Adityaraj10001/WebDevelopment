window.addEventListener('scroll', () => {
  const button = document.querySelector('.start-btn');
  const scrollY = window.scrollY;

  if (scrollY > window.innerHeight * 0.5) {
    button.classList.add('visible');
    button.classList.remove('hidden');
  } else {
    button.classList.remove('visible');
    button.classList.add('hidden');
  }
});
