#!/bin/bash
# usage: clockbench.sh <label>  -> llama-bench pp512/tg128 on IQ1_M while sampling GPU clock + temps
L=${1:-run}; OUT=~/src/bc250-agent/tuning/$L; mkdir -p $OUT
D=$(ls -d /sys/class/drm/card*/device | head -1)
HW=$(ls -d $D/hwmon/hwmon* | head -1)
( while true; do
    c=$(( $(cat $HW/freq1_input) / 1000000 ))
    t=$(( $(cat $HW/temp1_input) / 1000 ))
    p=$(sensors 2>/dev/null | awk '/PPT/{print $2}')
    v=$(cat $HW/in0_input 2>/dev/null)
    echo "$(date +%s.%N | cut -c1-14) $c ${t}C ${p}W ${v}mV"
    sleep 0.5
  done ) > $OUT/samples.txt &
SP=$!
llama-bench -m ~/models/Qwen3.6-35B-A3B-UD-IQ1_M.gguf -ngl 99 -fa 1 -p 512 -n 128 -r 3 -o md 2>/dev/null | tee $OUT/bench.md
kill $SP
echo "--- clock histogram (MHz: samples)"
awk '{print $2}' $OUT/samples.txt | sort | uniq -c | sort -rn | head -8
echo "--- max temp / max power"
awk '{gsub("C","",$3); if($3>m)m=$3} END{print m"C"}' $OUT/samples.txt
awk '{gsub("W","",$4); if($4>m)m=$4} END{print m"W"}' $OUT/samples.txt
