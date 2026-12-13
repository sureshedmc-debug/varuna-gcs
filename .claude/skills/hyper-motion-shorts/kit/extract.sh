#!/bin/bash
# name clip ss dur cx   (dur in output seconds)
cd /tmp/claude-0/s/674114345505/scratchpad/shorts/star
x(){ n=$1; c=broll/$2.mp4; mkdir -p br/$n; rm -f br/$n/*.jpg
 w=$(ffprobe -v error -select_streams v -show_entries stream=width,height -of csv=p=0 $c); iw=${w%,*}; ih=${w#*,}
 if [ $iw -gt $ih ]; then cr="crop=ih*9/16:ih:(iw-ow)*$5:0,"; else cr=""; fi
 nice ffmpeg -v error -y -ss $3 -t $4 -i $c -vf "${cr}scale=2160:3840:flags=lanczos,unsharp=5:5:0.6,eq=contrast=1.07:saturation=1.12,fps=30" -q:v 3 br/$n/f_%04d.jpg; echo "$n $(ls br/$n | wc -l)"; }
x e01 plane_ext 2 2.8 0.6
x e02 cabin2 8 3.1 0.72
x e03 earthrot 2 5.9 0.5
x e04 earthnight 10 5.7 0.5
x e05 rocket2 4 1.3 0.5
x e06 stars 3 3.8 0.45
x e07 window 20 4.8 0
x e08 wing2 2 5.6 0
x e09 cruise 10 5.6 0
x e10 earthnight 35 4.4 0.4
x e11 dish 5 3.9 0.5
x e12 jetphone 3 3.0 0.62
x e13 wing4k 1 6.6 0
