// بيانات تجريبية للمعاينة فقط
const ICONS={
ring:'<svg viewBox="0 0 48 48"><circle cx="24" cy="29" r="13"/><path d="M18 16l6-8 6 8z"/></svg>',
necklace:'<svg viewBox="0 0 48 48"><path d="M8 8c2 18 30 18 32 0"/><path d="M24 25l-5 7 5 8 5-8z"/></svg>',
earring:'<svg viewBox="0 0 48 48"><circle cx="24" cy="9" r="3"/><path d="M24 12v8"/><path d="M24 20c-8 6-8 18 0 20 8-2 8-14 0-20z"/></svg>',
bracelet:'<svg viewBox="0 0 48 48"><ellipse cx="24" cy="24" rx="17" ry="10"/><ellipse cx="24" cy="24" rx="12" ry="6"/></svg>',
bag:'<svg viewBox="0 0 48 48"><rect x="8" y="18" width="32" height="22" rx="2"/><path d="M17 18c0-10 14-10 14 0"/></svg>',
watch:'<svg viewBox="0 0 48 48"><circle cx="24" cy="24" r="10"/><path d="M24 18v6l4 3M19 14l1-8h8l1 8M19 34l1 8h8l1-8"/></svg>'};
const CATS=[['ring','خواتم'],['necklace','قلادات'],['earring','أقراط'],['bracelet','أساور'],['bag','حقائب'],['watch','ساعات']];
const PRODUCTS=[
{id:1,n:'خاتم لؤلؤ ذهبي',c:'ring',p:290,o:350,t:'جديد',s:24},
{id:2,n:'قلادة حرف Y',c:'necklace',p:420,s:12},
{id:3,n:'أقراط قطرة كريستال',c:'earring',p:180,o:220,t:'خصم',s:40},
{id:4,n:'سوار مطلي بالذهب',c:'bracelet',p:260,s:3},
{id:5,n:'حقيبة سهرة سوداء',c:'bag',p:690,t:'الأكثر مبيعاً',s:9},
{id:6,n:'ساعة نسائية كلاسيك',c:'watch',p:850,s:7},
{id:7,n:'طقم قلادة وأقراط',c:'necklace',p:560,o:640,t:'خصم',s:15},
{id:8,n:'خاتم توأم فضي',c:'ring',p:210,s:30}];
const SAR=v=>v.toLocaleString('en-US')+' ر.س';
