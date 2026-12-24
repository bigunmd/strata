# Render GTK 3 CSS from the public CSS custom properties. Fail on missing tokens.
NR == FNR {
    if ($1 ~ /^--/) {
        key = substr($1, 1, length($1)-1)
        sub(/^[^:]*: /, "")
        sub(/;$/, "")
        value[key] = $0
    }
    next
}
{
    while (match($0, /var\(--[a-z-]+\)/)) {
        key = substr($0, RSTART+4, RLENGTH-5)
        if (!(key in value)) { print "Unknown UI token " key > "/dev/stderr"; exit 1 }
        $0 = substr($0, 1, RSTART-1) value[key] substr($0, RSTART+RLENGTH)
    }
    print
}
