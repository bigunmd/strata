#!/usr/bin/env bash
set -euo pipefail
mkdir -p build/icons
cd build/icons
mkdir -p web linux macos windows
cp ../../assets/strata.svg .
for size in 16 20 24 32 40 48 64 96 128 180 192 256 512 1024; do
    app="linux/hicolor/$(printf '%dx%d' "$size" "$size")/apps"
    mkdir -p "$app"
    gdk-pixbuf-thumbnailer -s "$size" strata.svg "$app/strata.png"
    cp "$app/strata.png" "web/strata-$size.png"
done
perl - <<'PERL'
use strict;
use warnings;
sub png {
    my $n=shift;
    open my $in, '<:raw', "web/strata-$n.png" or die $!;
    local $/; my $data=<$in>;
    my ($w,$h)=unpack('x16NN',$data);
    die "Unexpected size: $n" unless $n==$w && $w==$h;
    return $data;
}
sub ico {
    my $file=shift;
    my $index=pack("vvv",0,1,scalar @_);
    my $offset=6+16*@_;
    my $pixels="";
    for my $n (@_) {
        my $bytes=png($n);
        $index.=pack("CCCCvvVV",$n%256,$n%256,0,0,1,32,length($bytes),$offset);
        $pixels.=$bytes;
        $offset+=length($bytes);
    }
    open my $out,'>:raw',$file or die $!;
    print $out $index,$pixels;
}
ico('windows/strata.ico',16,20,24,32,40,48,64,128,256);
ico('web/favicon.ico',16,24,32,48);
my %sizes=(icp4=>16,icp5=>32,icp6=>64,ic07=>128,ic08=>256,ic09=>512,ic10=>1024,ic11=>32,ic12=>64,ic13=>256,ic14=>512);
my $icons="";
for my $key (sort keys %sizes) {
    my $data=png($sizes{$key});
    $icons.=pack("a4N",$key,8+length($data)).$data;
}
open my $out,'>:raw','macos/strata.icns' or die $!;
print $out pack("a4N","icns",length($icons)+8),$icons;
PERL
zip -q -FS ../strata-icons.zip strata.svg web/strata-*.png web/favicon.ico linux/hicolor/*/apps/strata.png windows/strata.ico macos/strata.icns
