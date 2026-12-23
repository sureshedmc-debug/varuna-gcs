// Builds release/EmberPass-Setup-<version>.exe. Runs on Linux or Windows and needs makensis (NSIS 3) on the PATH.
import {packager} from '@electron/packager';import {execFileSync} from 'node:child_process';import crypto from 'node:crypto';import fs from 'node:fs';import path from 'node:path';
const D=import.meta.dirname,G=path.join(D,'..'),B=path.join(D,'build'),OUT=path.join(D,'release'),pkg=JSON.parse(fs.readFileSync(path.join(D,'package.json')));
fs.rmSync(B,{recursive:true,force:true});fs.mkdirSync(path.join(B,'app/game'),{recursive:true});fs.mkdirSync(OUT,{recursive:true});
for(const f of['index.html','style.css','src','assets','vendor'])fs.cpSync(path.join(G,f),path.join(B,'app/game',f),{recursive:true});
for(const f of['main.cjs','icon.png'])fs.copyFileSync(path.join(D,f),path.join(B,'app',f));
fs.writeFileSync(path.join(B,'app/package.json'),JSON.stringify({name:pkg.name,productName:pkg.productName,version:pkg.version,description:pkg.description,author:pkg.author,main:pkg.main}));
const [dir]=await packager({dir:path.join(B,'app'),out:B,name:'Ember Pass',executableName:'Ember Pass',platform:'win32',arch:'x64',electronVersion:pkg.devDependencies.electron,appVersion:pkg.version,icon:path.join(D,'icon.ico'),asar:true,prune:false,overwrite:true,win32metadata:{CompanyName:'Ember Pass',FileDescription:'Ember Pass',ProductName:'Ember Pass',InternalName:'Ember Pass',OriginalFilename:'Ember Pass.exe'}});
// The game needs only its own English text, so the other language packs are left out.
for(const f of fs.readdirSync(path.join(dir,'locales')))if(f!=='en-US.pak')fs.rmSync(path.join(dir,'locales',f));
const kb=Math.ceil(fs.readdirSync(dir,{recursive:true,withFileTypes:true}).filter(e=>e.isFile()).reduce((a,e)=>a+fs.statSync(path.join(e.parentPath,e.name)).size,0)/1024);
const exe=path.join(OUT,`EmberPass-Setup-${pkg.version}.exe`);fs.rmSync(exe,{force:true});
execFileSync('makensis',['-V2',`-DSRC=${dir}`,`-DOUT=${exe}`,`-DVERSION=${pkg.version}`,`-DKB=${kb}`,`-DICON=${path.join(D,'icon.ico')}`,path.join(D,'installer.nsi')],{stdio:'inherit'});
for(const f of fs.readdirSync(OUT))console.log(f,(fs.statSync(path.join(OUT,f)).size/1048576).toFixed(1)+' MB',crypto.createHash('sha256').update(fs.readFileSync(path.join(OUT,f))).digest('hex'));
