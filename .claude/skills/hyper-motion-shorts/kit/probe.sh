#!/bin/bash
# probe.sh id -> prints first working direct mp4 url
id=$1
for r in uhd_2160_3840 hd_1080_1920 uhd_3840_2160 hd_1920_1080 sd_720_1280 hd_1280_720; do for f in 30 25 24 60 50 29.97; do
 u="https://videos.pexels.com/video-files/$id/$id-${r}_${f}fps.mp4"
 c=$(curl -s -o /dev/null -w "%{http_code}" -I "$u"); [ "$c" = 200 ] && { echo "$id $u"; exit 0; }
done; done; echo "$id NONE"
