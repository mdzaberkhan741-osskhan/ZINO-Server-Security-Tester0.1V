import asyncio
import ipaddress
import re
import socket
from typing import Tuple

from config import DEFAULT_MC_PORT

_HOSTNAME_REGEX = re.compile(
    r"^(?=.{1,253}$)(?!-)[A-Za-z0-9-]{1,63}(?<!-)(\.[A-Za-z0-9-]{1,63})*\.?$"
)


def _parse_port(port_str: str) -> Tuple[bool, str, int]:
    if not port_str.isdigit():
        return False, "পোর্ট নম্বর অবশ্যই ১ থেকে ৬৫৫৩৫ এর মধ্যে একটি সংখ্যা হতে হবে।", 0
    port_num = int(port_str)
    if port_num < 1 or port_num > 65535:
        return False, "পোর্ট নম্বর ১ থেকে ৬৫৫৩৫ এর মধ্যে হতে হবে।", 0
    return True, "", port_num


def _is_public_ip(ip_obj: ipaddress._BaseAddress) -> bool:
    if (
        ip_obj.is_private
        or ip_obj.is_loopback
        or ip_obj.is_link_local
        or ip_obj.is_multicast
        or ip_obj.is_reserved
        or ip_obj.is_unspecified
    ):
        return False
    if isinstance(ip_obj, ipaddress.IPv4Address):
        if ip_obj in ipaddress.ip_network("100.64.0.0/10"):
            return False
    return True


def parse_server_address(raw_address: str) -> Tuple[bool, str, str, int]:
    if not raw_address or not isinstance(raw_address, str):
        return False, "সার্ভার ঠিকানা খালি রাখা যাবে না।", "", 0

    cleaned = raw_address.strip()
    if len(cleaned) > 260 or any(ch.isspace() for ch in cleaned):
        return False, "সার্ভার ঠিকানায় কোনো স্পেস বা অকার্যকর অক্ষর থাকতে পারবে না।", "", 0

    port = DEFAULT_MC_PORT
    if cleaned.startswith("["):
        if "]" not in cleaned:
            return False, "IPv6 ঠিকানার ফরম্যাট সঠিক নয়।", "", 0
        end_idx = cleaned.index("]")
        host = cleaned[1:end_idx].strip()
        rest = cleaned[end_idx + 1 :].strip()
        if rest:
            if not rest.startswith(":"):
                return False, "পোর্ট আলাদা করতে ':' ব্যবহার করুন।", "", 0
            ok_port, port_err, port = _parse_port(rest[1:].strip())
            if not ok_port:
                return False, port_err, "", 0
    elif ":" in cleaned:
        parts = cleaned.split(":")
        if len(parts) > 2:
            host = cleaned
        else:
            host = parts[0].strip()
            ok_port, port_err, port = _parse_port(parts[1].strip())
            if not ok_port:
                return False, port_err, "", 0
    else:
        host = cleaned

    host = host.rstrip(".")
    if not host:
        return False, "সার্ভার হোস্ট বা IP ঠিকানা পাওয়া যায়নি।", "", 0

    lowered = host.lower()
    if lowered in {"localhost", "ip6-localhost", "ip6-loopback"} or lowered.endswith(
        (".local", ".localhost", ".internal", ".lan", ".home")
    ):
        return False, "লোকাল বা প্রাইভেট ঠিকানা অনুমোদিত নয়। শুধুমাত্র পাবলিক সার্ভার দিন।", "", 0

    try:
        ip_obj = ipaddress.ip_address(host)
        if not _is_public_ip(ip_obj):
            return False, f"প্রাইভেট বা লোকাল IP ({host}) অনুমোদিত নয়।", "", 0
        return True, "", str(ip_obj), port
    except ValueError:
        pass

    if not _HOSTNAME_REGEX.match(host):
        return False, "সার্ভার ডোমেইন ফরম্যাট সঠিক নয় (যেমন: play.example.com)।", "", 0

    return True, "", host, port


async def validate_dns_and_public_target(host: str, port: int) -> Tuple[bool, str, str]:
    try:
        ip_obj = ipaddress.ip_address(host)
        if not _is_public_ip(ip_obj):
            return False, f"IP ঠিকানা {host} পাবলিক ইন্টারনেট IP নয়।", ""
        return True, "", str(ip_obj)
    except ValueError:
        pass

    loop = asyncio.get_running_loop()
    try:
        addr_info = await asyncio.wait_for(
            loop.getaddrinfo(host, port, type=socket.SOCK_STREAM),
            timeout=5.0,
        )
    except asyncio.TimeoutError:
        return False, f"'{host}' এর DNS তথ্য খুঁজতে সময় শেষ (Timeout) হয়ে গেছে।", ""
    except socket.gaierror:
        return False, f"'{host}' ঠিকানাটি DNS-এ খুঁজে পাওয়া যায়নি।", ""
    except OSError as exc:
        return False, f"DNS যাচাইয়ের সময় নেটওয়ার্ক সমস্যা হয়েছে: {exc}", ""

    if not addr_info:
        return False, f"'{host}' এর জন্য কোনো IP পাওয়া যায়নি।", ""

    for item in addr_info:
        sockaddr = item[4]
        if sockaddr:
            ip_str = sockaddr[0]
            try:
                ip_obj = ipaddress.ip_address(ip_str)
                if not _is_public_ip(ip_obj):
                    return False, f"'{host}' একটি প্রাইভেট/লোকাল IP ({ip_str})-এ রিজলভ হয়েছে, যা অনুমোদিত নয়।", ""
                return True, "", str(ip_obj)
            except ValueError:
                continue

    return False, f"'{host}' এর জন্য বৈধ পাবলিক IP পাওয়া যায়নি।", ""
