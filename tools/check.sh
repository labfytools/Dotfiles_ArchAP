#!/usr/bin/env bash
# Lance les tests du dépôt et résume les échecs.
# Usage : tools/check.sh             tests sans compositeur
#         tools/check.sh --headless  ajoute ceux qui démarrent un Sway privé
set -uo pipefail
cd "$(dirname "$(readlink -f "$0")")/.." || exit 1
export PYTHONDONTWRITEBYTECODE=1
# La barre tourne avec la version corrigée de Quickshell : tester la même.
patched=$HOME/.local/opt/quickshell-qt612-popup/bin/quickshell
[[ -x $patched ]] && export LABFY_TEST_QUICKSHELL=${LABFY_TEST_QUICKSHELL:-$patched}

# Ces tests démarrent un compositeur headless. Les essais visuels
# (tests/step15a, */visual.py, tests/dock/headless.py) restent à la main.
headless=(tests/dock/shell_load.py tests/quickshell/bar_panels.py
    tests/quickshell/sway_interactions.py tests/quickshell/test_labfy_lock.py)
failed=() total=0

run() {
    local file=${!#} log
    total=$((total + 1))
    if log=$(timeout 180 "$@" 2>&1); then
        printf 'ok     %s\n' "$file"
    else
        printf 'ÉCHEC  %s\n' "$file"
        tail -n 15 <<<"$log" | sed 's/^/       /'
        failed+=("$file")
    fi
}

mapfile -t tests < <(find tests quickshell -name 'test_*.py' -o -name 'test_*.js' | sort)
for test in "${tests[@]}"; do
    [[ " ${headless[*]} " == *" $test "* ]] && continue
    case $test in
        *.js) run node "$test" ;;
        *) if grep -q __main__ "$test"; then run python3 "$test"; else run python3 -m unittest "$test"; fi ;;
    esac
done
if [[ ${1-} == --headless ]]; then
    for test in "${headless[@]}"; do run python3 "$test"; done
else
    echo "Non lancés (compositeur) : ajouter --headless pour ${#headless[@]} tests de plus."
fi
echo "$((total - ${#failed[@]}))/$total réussis"
((${#failed[@]} == 0))
