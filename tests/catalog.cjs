const fs=require('node:fs'),assert=require('node:assert/strict'),vm=require('node:vm');
const html=fs.readFileSync(process.argv[2] || 'index.html','utf8');
const section=(a,b)=>{const i=html.indexOf(a),j=html.indexOf(b,i);assert(i>=0&&j>i,a);return html.slice(i,j)};
const code=[...html.matchAll(/^const (?:BANK_RAW|T2S|VOICE|ALIASES) = .*;/gm)].map(m=>m[0]).concat(
 section('function shuffle(', '\n'),section('const CJK =','/* ================= online preview'),section('const CATS =','const SINGER_SHOW'),section('const inYears =','const workMode ='),section('function diverseOrder(', 'function recentArtistPenalty('),
 '({BANK,SINGERS,THEMES,poolSel,diverseOrder})').join('\n');
const {BANK,SINGERS,THEMES,poolSel,diverseOrder}=vm.runInNewContext(code);
const theme=k=>poolSel({by:'theme',themes:[k]},0,2100);
const lang=(cats,y=0)=>poolSel({by:'lang',cats},y,2100);
console.log('languages', ...['zh','tw','en','yue','jp','kr','ot'].map(c=>c+' '+lang([c]).length));
console.log('themes', ...THEMES.map(([k])=>k+' '+theme(k).length));
const pool=lang(['zh','tw'],1990);
console.log('default',pool.length);
if(process.argv[2])process.exit();
for(const [k] of THEMES)assert(theme(k).length>=10,k);
assert.equal(theme('ktv100').length,100);
for(const a of ['Bruno Mars','Sia','P!nk','Kelly Clarkson','Avicii','拍謝少年','陳蕾','盧巧音'])assert(SINGERS.some(([name,n])=>name===a&&n>=20),a);
for(const t of ['我難過','死了都要愛','王妃'])assert(theme('zh-ktv').some(s=>s.title===t),t);
assert(!theme('zh-ktv').some(s=>['在青春迷失的咖啡館','明天見','下一頁的我'].includes(s.title)));
assert(theme('kr-ost').every(s=>s.work.kind==='韓劇'));
let seed=1203,hits=0;
const rng=()=>((seed=Math.imul(seed,1664525)+1013904223>>>0)/4294967296);
for(let i=0;i<100;i++){
 const ten=diverseOrder(pool,rng,null,new Set(),true).slice(0,10);
 assert.equal(new Set(ten.map(s=>s.id)).size,10);
 hits+=ten.filter(s=>s.tags.includes('hit')).length;
}
console.log('hits/1000',hits);assert(hits>600);
const yoasobi=poolSel({by:'singer',singers:['YOASOBI']},1990,2100);
assert(yoasobi.length>=37);
assert.equal(new Set(yoasobi.map(s=>s.key)).size,yoasobi.length);
assert(yoasobi.every(s=>s.artists.includes('YOASOBI')));
console.log('YOASOBI',yoasobi.length);
// asked for by a supporter: PLAVE as a singer of its own; and Korean groups and Japanese singers filled up to a full category
assert(poolSel({by:'singer',singers:['PLAVE']},1990,2100).length>=38);
for(const a of ['PLAVE','TWS','NCT 127','STAYC','MONSTA X','GOT7','TREASURE','NewJeans','BUMP OF CHICKEN','Vaundy','ずっと真夜中でいいのに。',"B'z",'aiko','YUI','ポルノグラフィティ',"L'Arc~en~Ciel",'サカナクション','緑黄色社会','星野源','UVERworld','ASIAN KUNG-FU GENERATION','Eve','Perfume','GLAY','周傳雄','孟庭葦','鄭智化','陳淑樺','張懸','Tank','無印良品','弦子','萬芳','張棟樑','梁文音','童安格','李玖哲'])assert(SINGERS.some(([name])=>name===a),a);
