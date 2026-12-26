const test = require('node:test');
const assert = require('node:assert/strict');
const {positions, summary, rupees} = require('../static/js/portfolio.js');
const trade = (type,qty,price,day,sym='ABC') => ({sym, type, qty, price, date:'2026-01-0'+day});
const buy = trade('BUY',10,100,1);
const quotes = new Map([['ABC',{price:115,change:5}]]);
const book = (rows, q=quotes) => summary(positions(rows), q);

test('closed holding has realized P&L but no day move or open value', () => {
  const s = book([trade('SELL',10,110,2),buy], new Map());
  assert.deepEqual([s.realized,s.total,s.cost,s.value,s.move,s.rows.length],[100,100,0,0,0,0]);
});
test('moving average on partial sale, sorted by trade date', () => {
  const s = book([buy,trade('SELL',8,105,3),trade('BUY',10,120,2)]);
  assert.deepEqual([s.cost,s.value,s.realized,s.unrealized,s.total,s.move],[1320,1380,-40,60,20,60]);
});
test('close and reopen resets cost without losing realized P&L', () => {
  const s=book([trade('BUY',2,120,3),trade('SELL',10,90,2),buy]);
  assert.deepEqual([s.cost,s.realized,s.total,s.move],[240,-100,-110,10]);
});
test('same-day records use logged order, with newest first as fallback', () => {
  const sell=trade('SELL',4,105,1);
  assert.equal(book([sell,buy]).cost,600);
  assert.equal(book([{...buy,logged:'01'},{...sell,logged:'02'}]).cost,600);
});
test('incomplete data never becomes zero profit', () => {
  const s=book([buy, trade('BUY',2,12,2,'XYZ')]);
  assert.equal(s.total,null);
  assert.equal(s.move,null);
  assert.equal(s.cost,1024);
  assert.equal(rupees(s.value),'—');
});
test('fallback price leaves day move unavailable and zero change is valid', () => {
  const s=book([buy],new Map([['ABC',{price:93,change:null}]]));
  assert.equal(s.total,-70);
  assert.equal(s.move,null);
  assert.equal(book([buy],new Map([['ABC',{price:93,change:0}]])).move,0);
});
test('unmatched sale or invalid trade blocks misleading totals', () => {
  for (const t of [trade('SELL',12,99,2),trade('BUY',0,100,3),trade('BUY',1,-1,4)]) {
    const s=book([t,buy]);
    assert.equal(s.issues.length,1);
    assert.equal(s.total,null);
  }
});
test('loss sign, Indian digit grouping and fractional rounding', () => {
  assert.equal(rupees(-125000.5,true),'−₹1,25,000.50');
  assert.equal(rupees(15,true),'+₹15.00');
  assert.equal(rupees(-0.00001,true),'₹0.00');
});
