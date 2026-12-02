import { execFileSync } from 'node:child_process';
import { cpSync, mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join, dirname } from 'node:path';
import { fileURLToPath } from 'node:url';

const root=dirname(fileURLToPath(import.meta.url));
const dist=join(root,'dist');
const work=mkdtempSync(join(tmpdir(),'haksa-docs-'));
const upstream=join(work,'archify');
const git=(...args)=>execFileSync('git',args,{stdio:'inherit'});
try{
  rmSync(dist,{recursive:true,force:true});
  mkdirSync(join(dist,'diagrams'),{recursive:true});
  mkdirSync(join(dist,'assets'),{recursive:true});
  mkdirSync(join(dist,'licenses'),{recursive:true});
  // Only this explicit allowlist enters the web output. No source repo is provided to the renderer.
  for(const name of ['index.html','b-guide.html','style.css','viewer.js'])cpSync(join(root,name),join(dist,name));
  for(const name of ['retrieval.gif','cache.gif'])cpSync(join(root,'assets',name),join(dist,'assets',name));
  for(const name of ['archify.txt','manim.txt'])cpSync(join(root,'licenses',name),join(dist,'licenses',name));
  git('init',upstream);
  git('-C',upstream,'remote','add','origin','https://github.com/tt-a1i/archify.git');
  git('-C',upstream,'fetch','--depth','1','origin','d6b0f71f25a3337ed2fcd09c973cacf67be7baba');
  git('-C',upstream,'checkout','--detach','FETCH_HEAD');
  for(const name of ['dialogue','recommendation']){
    const spec=JSON.parse(readFileSync(join(root,'specs',name+'.json'),'utf8'));
    if(spec.meta.repository||spec.components.some(c=>c.sources||c.source)||JSON.stringify(spec).includes('github.com/HaksaPick'))throw Error('Private source references forbidden');
    const out=join(work,name+'.html');
    execFileSync(process.execPath,[join(upstream,'archify/bin/archify.mjs'),'deliver','architecture',join(root,'specs',name+'.json'),out,'--quality','showcase','--no-update-notice','--json'],{cwd:work,stdio:'inherit'});
    const html=readFileSync(out,'utf8');
    if(!html.includes('<html')||html.includes('github.com/HaksaPick')||html.includes('2aa59b73b17e9ef85d75ef13335a2513df63bbfe'))throw Error('Invalid or private HTML');
    writeFileSync(join(dist,'diagrams',name+'.html'),html.replace(/<head([^>]*)>/i,'<head$1><meta name="robots" content="noindex,nofollow">'));
  }
  console.log('Static documentation site ready: dist/');
}catch(error){rmSync(dist,{recursive:true,force:true});throw error}
finally{rmSync(work,{recursive:true,force:true});}
