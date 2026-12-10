// 静态守卫：h 是 createElement 别名，回调参数不得遮蔽它（会变成 "h is not a function"）
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';

const file = resolve(process.env.CLIENT_JS || 'client.js');
const src = readFileSync(file, 'utf8');
const bad = [/\.map\(\(h\b/g, /\bforEach\(\(h\b/g];
const hit = bad.some((re) => re.test(src));
if (hit) {
  console.error('lint-client: 回调参数使用了 h，会遮蔽 createElement 别名');
  process.exit(1);
}
if (/\bconst ui\b/.test(src) === false && /\bui\b\s*&&/.test(src)) {
  console.error('lint-client: 引用了未声明的 ui');
  process.exit(1);
}
console.log('lint-client ok');
