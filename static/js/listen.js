// Listen to someone's life (listen.html)
// When one recording ends, the next one starts, and only one plays at a time.

const players = Array.from(document.querySelectorAll('.listen-list audio'));

players.forEach((audio, i) => {
  audio.addEventListener('play', () => {
    players.forEach((other) => {
      if (other !== audio) other.pause();
    });
  });

  audio.addEventListener('ended', () => {
    const next = players[i + 1];
    if (next) {
      next.scrollIntoView({ behavior: 'smooth', block: 'center' });
      next.play();
    }
  });
});
