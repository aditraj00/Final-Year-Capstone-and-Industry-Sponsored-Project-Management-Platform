document.querySelectorAll('.chart-group').forEach((group) => {
  const bars = [...group.querySelectorAll('.bar')];
  const max = Math.max(1, ...bars.map((bar) => Number(bar.dataset.value) || 0));
  bars.forEach((bar) => { bar.style.width = `${Math.max(3, ((Number(bar.dataset.value) || 0) / max) * 100)}%`; });
});
