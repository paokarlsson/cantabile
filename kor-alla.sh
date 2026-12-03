#!/usr/bin/env bash
# Kör allt för låtarna i biblioteket (bibliotek/<artist>/<album>/<låt>/):
#   1. karaoke.py  Whisper lyssnar, tider per ord -> tider.json, karaoke/, granskning/rapport.txt
#   2. luckor.py   sång som saknas i texten; lyssnar om på luckorna utan ledtråd -> arbete/luckor.json
#   3. granska.py  Claude föreslår text för luckorna -> granskning/granska.md och forslag.txt
#
#   ./kor-alla.sh                alla låtar
#   ./kor-alla.sh casa ritorno   bara de här (låt-id, se python3 bibliotek.py)
#
# Whispers resultat sparas per låt (arbete/), så en avbruten körning kan
# startas om: klara låtar går på några sekunder. Inget läggs in i sing-appen.
set -uo pipefail
cd "$(dirname "$(readlink -f "$0")")"
mkdir -p loggar
log="loggar/kor-alla-$(date +%Y%m%d-%H%M).log"

python3 bibliotek.py --ids "$@" > /dev/null || exit 1   # okända id avbryter här
mapfile -t ids < <(python3 bibliotek.py --ids "$@")
[[ ${#ids[@]} -eq 0 ]] && { echo "Inga låtar i biblioteket."; exit 1; }
exec > >(tee -a "$log") 2>&1

fel=()
for id in "${ids[@]}"; do
  echo "=== [$(date +%H:%M)] $id"
  uv run -q karaoke.py "$id" < /dev/null \
    | tr '\r' '\n' | grep -v 'lyssnar …' || fel+=("$id: karaoke.py")
done

echo; echo "=== [$(date +%H:%M)] Luckor"
uv run -q luckor.py "${ids[@]}" < /dev/null || fel+=("luckor.py")

echo; echo "=== [$(date +%H:%M)] Claude granskar"
python3 granska.py "${ids[@]}" < /dev/null || fel+=("granska.py")

echo; echo "=== [$(date +%H:%M)] Klart: ${#ids[@]} låtar. Granska granskning/granska.md i låtens mapp."
for f in bibliotek/*/*/*/granskning/forslag.txt; do
  [[ -f $f ]] || continue
  id=$(basename "$(dirname "$(dirname "$f")")")
  [[ " ${ids[*]} " == *" $id "* ]] && echo "  förslag: $f"
done
if [[ ${#fel[@]} -gt 0 ]]; then
  echo "Fel:"; printf '  %s\n' "${fel[@]}"; echo "Logg: $log"; exit 1
fi
echo "Logg: $log"
