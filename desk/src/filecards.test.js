// node filecards.test.js -> FILECARDS_TESTS_OK
var fs = require('fs'), assert = require('assert'), n = 0;
function ok(c, m) { assert.ok(c, m); n++; }

var src = fs.readFileSync(__dirname + '/app.js', 'utf8');
var fn = new Function('return ' + src.match(/function fcSize\(n\) \{[^}]+\}/)[0])();
var fcSize = fn;
var fcKeySrc = src.match(/function fcKey\(m\) \{[^}]+\}/)[0];
var fcKey = new Function('curId', 'return ' + fcKeySrc)(null);

ok(fcSize(0) === '', 'fcSize(0) hidden');
ok(fcSize(undefined) === '' && fcSize(null) === '', 'fcSize(undefined/null) hidden');
ok(fcSize(10417) === '10 KB', 'bytes-only entry value formats');
ok(/c\.size != null \? c\.size : c\.bytes/.test(src), 'card uses bytes when size is missing');
ok(fcSize(2048) === '2 KB', 'fcSize(2048)');
ok(fcSize(1572864) === '1.5 MB', 'fcSize(1572864)');

var m1 = { ts: 1000, text: 'hello /path/to/file.txt world' };
var m2 = { ts: 1000, text: 'different text /other/path.jpg' };
ok(fcKey(m1) !== fcKey(m2), 'fcKey differs for different text');

console.log('FILECARDS_TESTS_OK ' + n);
