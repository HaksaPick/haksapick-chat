// Dependency-free deterministic SVG renderer; no model calls or network.
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
function esc(x){return String(x).replace(/&/g,"&amp;").replace(/</g,"&lt;").replace(/>/g,"&gt;").replace(/"/g,"&quot;").replace(/'/g,"&apos;")}
function render(c){
 if(!/^[a-z0-9-]+$/.test(c.id)||!["%","ms","USD"].includes(c.unit)||!Array.isArray(c.series)||!c.series.length||c.series.length>30)throw Error("invalid_chart");
 const vals=c.series.map(row=>{const [label,n,d]=row;if(typeof label!=="string"||!Number.isFinite(n)||n<0||(c.unit==="%"&&(!Number.isInteger(n)||!Number.isInteger(d)||d<=0||n>d)))throw Error("invalid_metric");return c.unit==="%"?100*n/d:n;});
 const max=c.unit==="%"?100:Math.max(...vals,1e-9)*1.12;
 const h=130+c.series.length*40;
 const a=[`<svg xmlns="http://www.w3.org/2000/svg" width="860" height="${h}" viewBox="0 0 860 ${h}" role="img">`,`<title>${esc(c.title)}</title>`,`<desc>${esc(c.note)}</desc>`,`<rect width="860" height="${h}" rx="12" fill="#fff"/>`,`<g font-family="Arial, sans-serif" fill="#172033">`,`<text x="24" y="32" font-size="22" font-weight="bold">${esc(c.title)}</text>`,`<text x="24" y="55" font-size="12" fill="#526174">${esc(c.note)}</text>`];
 c.series.forEach(([label,n,d],i)=>{const y=78+i*40,w=(vals[i]/max*425).toFixed(2),value=c.unit==="%"?`${vals[i].toFixed(1)}% (${n}/${d})`:c.unit==="USD"?`$${n.toFixed(6)}`:`${n} ms`;a.push(`<text x="24" y="${y+17}" font-size="14">${esc(label)}</text>`,`<rect x="218" y="${y}" width="425" height="24" rx="4" fill="#e8edf3"/>`,`<rect x="218" y="${y}" width="${w}" height="24" rx="4" fill="${i===c.series.length-1?"#176e61":"#4f789c"}"/>`,`<text x="654" y="${y+17}" font-size="14" font-weight="bold">${esc(value)}</text>`);});
 a.push(`<text x="24" y="${h-16}" font-size="11" fill="#526174">Source: committed evaluation summary | automatic metrics, scope as stated</text>`,"</g>","</svg>");return a.join("\n")+"\n";
}
const root=path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const check=process.argv.includes('--check');
const args=process.argv.slice(2).filter(x=>x!=='--check');
if(args.length>1) throw Error('usage: node scripts/render_evidence.mjs [--check] [reviewed-metrics.json]');
const input=args[0]||path.join(root,'docs/experiments/metrics_20261126.json');
const data=JSON.parse(fs.readFileSync(input,'utf8'));
if(data.schema_version!==1||!Array.isArray(data.charts)) throw Error('invalid_metrics');
const ids=new Set();
for(const c of data.charts){
 if(ids.has(c.id)) throw Error('duplicate_chart');ids.add(c.id);
 const svg=render(c), out=path.join(root,'docs/figures',c.id+'.svg');
 // Git on Windows can check out text as CRLF; compare canonical LF content.
 if(check){if(fs.readFileSync(out,'utf8').replace(/\r\n/g,'\n')!==svg)throw Error('stale_figure:'+c.id);}
 else fs.writeFileSync(out,svg,'utf8');
}
console.log((check?'Verified ':'Rendered ')+ids.size+' SVG figures.');
