# os: solaris10
# 이 서버에서 목적지로 TCP 접속 시험(perl, 3초). 입력: TARGETS='ip:port ip:port'
LC_ALL=C; export LC_ALL
# Solaris 10의 /usr/bin/awk·grep은 옛 버전이라 POSIX 도구를 먼저 찾는다(Linux에는 이 폴더가 없어 영향 없음)
PATH=/usr/xpg4/bin:$PATH; export PATH
main() {
  for t in ${TARGETS:-}; do
    h=${t%:*}; p=${t##*:}
    r=`/usr/bin/perl -MIO::Socket::INET -e '
      my $s = IO::Socket::INET->new(PeerAddr => $ARGV[0], PeerPort => $ARGV[1], Proto => "tcp", Timeout => 3);
      if ($s) { print "ok" } elsif ($! =~ /refused/i) { print "refused" } elsif ($! =~ /timed|timeout|route/i || $@ =~ /timeout/i) { print "timeout" } else { print "error" }' "$h" "$p" 2>/dev/null`
    [ -n "$r" ] || r=error
    printf 'tcp\t%s\t%s\t%s\n' "$h" "$p" "$r"
  done
}
[ -n "$DARKFISH_NO_MAIN" ] || main
