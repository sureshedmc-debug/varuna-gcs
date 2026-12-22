// Photo-scanned materials. Images decode in parallel; ground layers are packed into texture arrays so one shader can blend them.
// Sources: textures, plants, boulders and sky from Poly Haven (CC0). Leaf sprigs and bark from ez-tree, Copyright (c) 2024 Daniel Greenheck, MIT licence; see assets/CREDITS.txt.
import * as T from '../vendor/three.module.min.js';
const NAMES=['sky','leaf','leaf_a','bark0','bark1','bark2','bark3','stone1','stone1_n','stone2','stone2_n','litter','grass','rock','moss','asphalt','concrete','litter_n','grass_n','rock_n','moss_n','asphalt_n','concrete_n'];
export const LAYER={litter:0,grass:1,rock:2,moss:3,asphalt:4,concrete:5};
const src=n=>(globalThis.__IMG&&globalThis.__IMG[n])||new URL('../assets/'+n+'.webp',import.meta.url).href;
const img=u=>new Promise((ok,no)=>{const i=new Image();i.onload=()=>ok(i);i.onerror=()=>no(Error('asset'));i.src=u;});
// Some hosts allow same-origin fetches but not same-origin <img>, others the reverse, so try both.
const one=async n=>{const u=src(n);if(!u.startsWith('data:'))try{const r=await fetch(u);if(r.ok){const b=URL.createObjectURL(new Blob([await r.arrayBuffer()],{type:'image/webp'}));try{return await img(b);}finally{URL.revokeObjectURL(b);}}}catch{}return img(u);};
const px=(im,w,h)=>{const c=document.createElement('canvas');c.width=w;c.height=h;const g=c.getContext('2d',{willReadFrequently:true});g.drawImage(im,0,0,w,h);return g.getImageData(0,0,w,h).data;};
function array(L,s,srgb){const d=new Uint8Array(s*s*4*L.length);L.forEach((im,i)=>d.set(px(im,s,s),i*s*s*4));const t=new T.DataArrayTexture(d,s,s,L.length);t.format=T.RGBAFormat;t.type=T.UnsignedByteType;t.wrapS=t.wrapT=T.RepeatWrapping;t.magFilter=T.LinearFilter;t.minFilter=T.LinearMipmapLinearFilter;t.generateMipmaps=true;if(srgb)t.colorSpace=T.SRGBColorSpace;t.needsUpdate=true;return t;}
function tex(im,srgb,max){let s=im;if(max&&im.width>max){s=document.createElement('canvas');s.width=max;s.height=im.height*max/im.width;s.getContext('2d').drawImage(im,0,0,s.width,s.height);}const t=new T.Texture(s);t.wrapS=t.wrapT=T.RepeatWrapping;t.minFilter=T.LinearMipmapLinearFilter;t.generateMipmaps=true;if(srgb)t.colorSpace=T.SRGBColorSpace;t.needsUpdate=true;return t;}
/** small: half-size textures for phones and weak GPUs. */
export async function load(small,cb){let n=0;const I={};await Promise.all(NAMES.map(async k=>{I[k]=await one(k);cb(++n/NAMES.length);}));
  const g=L=>L.map(k=>I[k]),A={small};A.albedo=array(g(['litter','grass','rock','moss','asphalt','concrete']),small?512:1024,true);A.normal=array(g(['litter_n','grass_n','rock_n','moss_n','asphalt_n','concrete_n']),small?256:512,false);A.bark=array(g(['bark0','bark1','bark2','bark3']),small?256:512,true);
  A.leaf=tex(I.leaf,true,small?1024:0);A.leafA=tex(I.leaf_a,false,small?1024:0);A.stone=[tex(I.stone1,true,small?512:0),tex(I.stone2,true,small?512:0)];A.stoneN=[tex(I.stone1_n,false),tex(I.stone2_n,false)];
  A.sky=tex(I.sky,false,small?1536:0);A.sky.wrapT=T.ClampToEdgeWrapping;A.sky.generateMipmaps=false;A.sky.minFilter=T.LinearFilter;return A;}
