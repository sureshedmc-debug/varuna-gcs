#!/bin/bash
# usage: chunk.sh dir a b out  -> renders with retries until frame count matches
cd /tmp/claude-0/s/674114345505/scratchpad/shorts
d=$1; a=$2; b=$3; out=$4; exp=$(python3 -c "print(round(($b-$a)*30))")
for try in 1 2 3; do
  PAGE=$d PORT=8770 node render.cjs video 2160 3840 $a $b $out > $out.log 2>&1
  n=$(ffprobe -v error -count_packets -select_streams v -show_entries stream=nb_read_packets -of csv=p=0 $out 2>/dev/null || echo 0)
  echo "$out try$try frames=$n expected~$exp"
  [ -n "$n" ] && [ $(( n - exp )) -ge -2 ] && [ $(( n - exp )) -le 2 ] && exit 0
done
exit 1
