const outcomeFilter = document.querySelector('#rank-outcome');
if (outcomeFilter) {
  outcomeFilter.addEventListener('change', () => {
    let visible = 0;
    for (const game of document.querySelectorAll('.rank-game')) {
      game.hidden = outcomeFilter.value !== 'all' && game.dataset.outcome !== outcomeFilter.value;
      if (!game.hidden) visible++;
    }
    document.querySelector('#rank-empty').hidden = visible !== 0;
  });
}
