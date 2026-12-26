/* Long holdings at moving average cost. Existing records are newest first.
   Unmatched sales stay in the log, but must not be treated as open shorts. */
const StockPortfolio = (() => {
  const money = new Intl.NumberFormat('en-IN', {minimumFractionDigits: 2, maximumFractionDigits: 2});
  function rupees(n, signed = false) {
    if (!Number.isFinite(n)) return '—';
    const digits = money.format(Math.abs(n));
    const sign = digits === '0.00' ? '' : n < 0 ? '−' : signed ? '+' : '';
    return sign + '₹' + digits;
  }

  function positions(trades) {
    const books = new Map();
    // Stable order for old same-day entries without timestamps.
    const ordered = [...trades].reverse().sort((a, b) =>
      (a.date || '').localeCompare(b.date || '') || (a.logged || '').localeCompare(b.logged || ''));
    for (const t of ordered) {
      if (!books.has(t.sym)) books.set(t.sym, {sym:t.sym, qty:0, cost:0, realized:0});
      const p = books.get(t.sym);
      const q = Number(t.qty), price = Number(t.price);
      if (p.issue) continue;
      if (!Number.isSafeInteger(q) || q <= 0 || !Number.isFinite(price) || price <= 0 ||
          !['BUY','SELL'].includes(t.type) || !t.date) {
        p.issue = 'Check trade details';
      } else if (t.type === 'BUY') {
        p.qty += q;
        p.cost += price * q;
      } else if (q > p.qty) {
        p.issue = 'Missing buy or short sale';
      } else {
        const avg = p.cost / p.qty;
        p.realized += (price - avg) * q;
        p.qty -= q;
        p.cost = avg * p.qty;
      }
    }
    return [...books.values()];
  }

  function summary(books, quotes) {
    const rows = books.filter(p => !p.issue && p.qty > 0).map(p => {
      const quote = quotes.get(p.sym);
      const price = quote?.price;
      const value = Number.isFinite(price) && price > 0 ? p.qty * price : null;
      const change = quote?.change;
      return {...p, price, value, fallback:quote?.fallback,
        move: Number.isFinite(change) && value !== null ? change * p.qty : null,
        unrealized: value === null ? null : value - p.cost};
    });
    const issues = books.filter(p => p.issue);
    const sum = (list, key) => issues.length || list.some(p => !Number.isFinite(p[key]))
      ? null : list.reduce((total, p) => total + p[key], 0);
    const realized = sum(books, 'realized'), unrealized = sum(rows, 'unrealized');
    return {rows, issues, cost:sum(rows,'cost'), value:sum(rows,'value'), move:sum(rows,'move'),
      realized, unrealized, total:realized === null || unrealized === null ? null : realized + unrealized};
  }
  return {positions, summary, rupees};
})();
if (typeof module !== 'undefined') module.exports = StockPortfolio;
