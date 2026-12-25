use strict;
use warnings;
use Encode ();
use Cwd qw(abs_path);
use File::Basename qw(dirname);
use File::Path qw(make_path);
use File::Spec;
use JSON::PP qw(decode_json encode_json);

my $dir=shift or die "Choose an output directory";
my $root=abs_path('.');
my $pages="https://bigunmd.github.io/strata/";
my $repo="https://github.com/bigunmd/strata/blob/main/";
my $contract="sdk/v1/contract.json";
my @order=qw(index sdk/quickstart apps/square-lab/index sdk/agents sdk/signing sdk/reference runtime desktop packages releases linux-sandbox publishing);
my @guides=qw(sdk/agents sdk/quickstart sdk/reference sdk/signing);

sub readfile {
    my ($path)=@_;
    open my $file,'<:raw',$path or die "$path: $!";
    local $/;
    return scalar <$file>;
}
sub put {
    my ($path,$text)=@_;
    make_path(dirname($path));
    open my $file,'>:raw',$path or die "$path: $!";
    print $file $text;
    close $file or die $!;
}
sub page {
    my ($name)=@_;
    $name=~s{(^|/)index$}{$1};
    return $name eq '' || $name=~m{/$} ? $name : "$name/";
}
sub target {
    my ($src,$href,$absolute)=@_;
    return $href if $href=~m{^(?:#|https?://|mailto:)};
    my ($file,$fragment)=split /#/,$href,2;
    my $path=abs_path("docs/".dirname($src)."/$file");
    die "Broken link in $src to $href\n" unless $path && -f $path && $path=~s{^\Q$root\E/}{};
    my $anchor=defined($fragment) ? "#$fragment" : "";
    return "$repo$path$anchor" unless $path eq $contract || $path=~s{^docs/}{};
    my $doc=$path=~s/\.md$//;
    $path=page($path) if $doc;
    return "$pages$path$anchor" if $absolute;
    $path.="index.md" if $doc;
    return File::Spec->abs2rel("$dir/$path",$dir."/".page($src)).$anchor;
}
sub transform {
    my ($src,$absolute)=@_;
    my $data=readfile("docs/$src.md");
    $data=~s/\]\(([^)\s]+)\)/"](".target($src,$1,$absolute).")"/ge;
    return $data;
}

my $manifest=readfile("sdk/starter/app.toml");
my $reference=readfile("docs/sdk/reference.md");
my $spec=decode_json(readfile($contract));
die "Starter drift" unless index($reference,$manifest)>=0;
for my $key (qw(sdk actions protocol)) {
    die "SDK version mismatch" unless $manifest=~/^$key = $spec->{$key}$/m;
}
my $codec=JSON::PP->new->canonical;
my %cases=map { $codec->encode($_)=>1 } @{decode_json(readfile("sdk/starter/cases.json"))};
while ($reference=~/^\x60\x60\x60json\n(.*?)\n\x60\x60\x60/msg) {
    for my $case (@{decode_json($1)}) { die "Unknown JSON case" unless $cases{$codec->encode($case)}; }
}
my $summary="# Strata\n\n";
my %titles;
my @search;
for my $src (@order) {
    my $text=transform($src,0);
    $text=~/^# (.*)$/m or die "Missing title $src";
    $titles{$src}=$1;
    push @search, {title=>Encode::decode_utf8($titles{$src}), location=>page($src), text=>Encode::decode_utf8($text)};
    my $path=page($src)."index.md";
    $summary.="- [$1]($path)\n";
    put("$dir/$path",$text);
}
put("$dir/SUMMARY.md",$summary);
put("$dir/search/search_index.json",encode_json({docs=>\@search}));
put("$dir/assets/strata.svg",readfile("assets/strata.svg"));
my $index="# Strata SDK v1\n\n";
my $full=$index;
my $wiki="# Strata developer guides\n\n";
for my $src (@guides) {
    $full.=transform($src,1)."\n";
    $index.="- [$titles{$src}]($pages$src/)\n";
    $wiki.="- [$titles{$src}](".$repo."docs/$src.md)\n";
}
put("$dir/llms.txt",$index."- [Contract]($pages$contract)\n- [Full SDK context](".$pages."llms-full.txt)\n");
put("$dir/llms-full.txt",$full."# SDK contract\n\n".readfile($contract));
put("$dir/$contract",readfile($contract));
put("$dir/../Home.md",$wiki."\n[All guides](".$repo."docs/index.md)\n");
