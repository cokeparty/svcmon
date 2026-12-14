# os: solaris10
# 이 서버에서 목적지로 TCP 접속 시험(perl, 3초). 입력: TARGETS='ip:port ip:port'
LC_ALL=C; export LC_ALL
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
[ -n "$SVCMON_NO_MAIN" ] || main
