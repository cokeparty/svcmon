import pytest

from conftest import CHECKS, FIX
from fakes import ALL_OK, FakeExecutor, FakeProbe, err
from darkfish.firewall import explain, explain_many
from darkfish.inventory import load_inventory
from darkfish.links import run_links
from darkfish.parse import parse_records
from darkfish.store import Store
from test_collect_scripts import BASH, run_script_with_fakes

INV = load_inventory(FIX / "inv_ok")


def fw(text):
    return parse_records(text).other


def test_explain_not_listening():
    r = explain("db01", 1521, set(), fw("fw\tnone\t-\n"))
    assert r["verdict"] == "not_listening" and "1521" in r["text"] and "db01" in r["text"]


def test_explain_loopback_only():
    r = explain("db01", 5432, {"127.0.0.1", "::1"}, fw("fw\tnone\t-\n"))
    assert r["verdict"] == "loopback_only" and "127.0.0.1" in r["text"]


def test_explain_firewalld_blocked():
    r = explain("db01", 1521, {"0.0.0.0"}, fw("fw\tfirewalld\trunning\nfwzone\tpublic\nfwallow\tpublic\t22/tcp\n"))
    assert r["verdict"] == "fw_blocked" and "public" in r["text"] and "1521/tcp" in r["text"]
    assert r["check_cmd"] == "sudo firewall-cmd --zone=public --list-all"


def test_explain_firewalld_range_allows():
    r = explain("db01", 8080, {"*"}, fw("fw\tfirewalld\trunning\nfwzone\tpublic\nfwallow\tpublic\t8000-8100/tcp\n"))
    assert r["verdict"] == "fw_open"


def test_explain_open_suspects_network():
    r = explain("db01", 1521, {"0.0.0.0"}, fw("fw\tfirewalld\trunning\nfwzone\tpublic\nfwallow\tpublic\t1521/tcp\n"))
    assert r["verdict"] == "fw_open" and "중간 네트워크 장비" in r["text"]


def test_explain_unknown_when_no_fw_data():
    assert explain("db01", 1521, {"0.0.0.0"}, None)["verdict"] == "fw_unknown"
    assert explain("db01", 1521, {"0.0.0.0"}, {})["verdict"] == "fw_unknown"


def test_explain_rich_rules_unknown():
    r = explain("db01", 1521, {"0.0.0.0"}, fw("fw\tfirewalld\trunning\nfwzone\tpublic\nfwrich\tpublic\t"
                                              "rule family=ipv4 source address=10.1.2.0/24 port port=1521 protocol=tcp accept\n"))
    assert r["verdict"] == "fw_unknown" and r["evidence"]


def test_iptables_drop_policy():
    o = fw("fw\tiptables\t-\nfwipt\t-P INPUT DROP\nfwipt\t-A INPUT -p tcp -m tcp --dport 22 -j ACCEPT\n")
    assert explain("db01", 8080, {"0.0.0.0"}, o)["verdict"] == "fw_blocked"
    assert explain("db01", 22, {"0.0.0.0"}, o)["verdict"] == "fw_open"


def test_iptables_catch_all_reject():
    o = fw("fw\tiptables\t-\nfwipt\t-P INPUT ACCEPT\nfwipt\t-A INPUT -m state --state RELATED,ESTABLISHED -j ACCEPT\n"
           "fwipt\t-A INPUT -i lo -j ACCEPT\nfwipt\t-A INPUT -p tcp -m state --state NEW -m tcp --dport 8009 -j ACCEPT\n"
           "fwipt\t-A INPUT -j REJECT --reject-with icmp-host-prohibited\n")
    assert explain("db01", 8080, {"0.0.0.0"}, o)["verdict"] == "fw_blocked"
    assert explain("db01", 8009, {"0.0.0.0"}, o)["verdict"] == "fw_open"


def test_ipfilter_online_is_unknown_with_rules():
    r = explain("was01", 8080, {"*"}, fw("fw\tipfilter\tonline\nfwipf\tblock in all\n"))
    assert r["verdict"] == "fw_unknown" and r["evidence"] == ["block in all"]


def test_explain_many_runs_once_per_host_and_skips_windows():
    ex = FakeExecutor({}, by_script={("db01", "fwinfo"): "listen\t0.0.0.0\t8629\nfw\tnone\t-\n"})
    r = explain_many(INV, ex, CHECKS, [("db01", 8629), ("db01", 9999)])
    assert [n for _, n, _ in ex.calls_summary] == ["fwinfo"] and ex.calls_summary[0][2] is True  # sudo
    assert r[("db01", 8629)]["verdict"] == "fw_open" and r[("db01", 9999)]["verdict"] == "not_listening"


def test_explain_many_sudo_failure_is_unknown():
    ex = FakeExecutor({}, by_script={("db01", "fwinfo"): err("sudo")})
    assert explain_many(INV, ex, CHECKS, [("db01", 8629)])[("db01", 8629)]["verdict"] == "fw_unknown"


def test_links_broken_edge_has_fw_text(tmp_path):
    ex = FakeExecutor(results=ALL_OK, by_script={
        ("was01", "tcpprobe"): "tcp\t10.1.3.21\t8629\ttimeout\n",
        ("db01", "fwinfo"): "listen\t0.0.0.0\t8629\nfw\tfirewalld\trunning\nfwzone\tpublic\nfwallow\tpublic\t22/tcp\n"})
    rep = run_links(INV, ex, Store(tmp_path / "d.db"), CHECKS, probe_mod=FakeProbe())
    e = next(x for x in rep["edges"] if x["src"] == "was01-portal" and x["dst"] == "db01-tibero")
    assert e["fw"]["verdict"] == "fw_blocked" and "8629/tcp" in e["reason"] and e["reason"].startswith("타임아웃")


@pytest.mark.skipif(not BASH, reason="bash 없음")
def test_fwinfo_linux_script_expands_services(tmp_path):
    (tmp_path / "zones.txt").write_text("public\n  interfaces: eth0\n", encoding="utf-8", newline="\n")
    fake = {"_listen": "listen.txt"}
    (tmp_path / "listen.txt").write_text("State Recv-Q Send-Q Local Address:Port Peer Address:Port\n"
                                         "LISTEN 0 128 0.0.0.0:1521 0.0.0.0:*\n", encoding="utf-8", newline="\n")
    # firewall-cmd 흉내: 인자에 따라 다른 답
    fwcmd = ('_fwcmd() { case "$*" in --state) return 0 ;; --get-active-zones) cat "' + str(tmp_path / "zones.txt").replace("\\", "/")
             + '" ;; "--zone=public --list-ports") echo "8080/tcp" ;; "--zone=public --list-services") echo "ssh http" ;;'
             ' "--info-service=ssh") printf "ssh\\n  ports: 22/tcp\\n" ;; "--info-service=http") printf "http\\n  ports: 80/tcp\\n" ;;'
             ' "--zone=public --list-rich-rules") ;; esac; }; _has() { true; }')
    out = run_script_with_fakes("checks/linux/fwinfo.sh", tmp_path, fake, extra=fwcmd)
    o = parse_records(out)
    assert o.listen_addrs == {1521: {"0.0.0.0"}}
    assert o.other["fw"] == [["firewalld", "running"]] and o.other["fwzone"] == [["public"]]
    assert sorted(x[1] for x in o.other["fwallow"]) == ["22/tcp", "80/tcp", "8080/tcp"]


def test_explain_many_unreachable_host_says_so():
    ex = FakeExecutor({}, by_script={("db01", "fwinfo"): err("timeout")})
    r = explain_many(INV, ex, CHECKS, [("db01", 8629)])[("db01", 8629)]
    assert r["verdict"] == "fw_unknown" and "접속하지 못해" in r["text"]
