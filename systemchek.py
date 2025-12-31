#!/usr/bin/env python3
"""
sysinfo.py
Çalıştığın makineden gerçek sistem bilgilerini toplayıp hem
konsola yazdırır hem de 'system_report.json' olarak kaydeder.
"""

import os
import platform
import socket
import getpass
import uuid
import json
import time
import datetime
import shutil
import subprocess

# opsiyonel, yoksa bazı özellikler eksik olur
try:
    import psutil
except Exception:
    psutil = None

# GPU yardımcı: GPUtil varsa kullan, yoksa nvidia-smi dene
try:
    import GPUtil
except Exception:
    GPUtil = None

# Distro bilgisi için: distro paketi yoksa /etc/os-release oku (Linux)
try:
    import distro
except Exception:
    distro = None

def read_file_first_line(path):
    try:
        with open(path, "r", encoding="utf-8", errors="ignore") as f:
            return f.readline().strip()
    except Exception:
        return None

def get_os_info():
    system = platform.system()
    info = {"system": system, "platform": platform.platform(), "kernel": platform.release(), "architecture": platform.machine()}
    if system == "Linux":
        if distro:
            info["distro"] = " ".join(distro.linux_distribution(full_distribution_name=False))
        else:
            # fallback: /etc/os-release
            try:
                lines = open("/etc/os-release", "r", encoding="utf-8").read().splitlines()
                d = {}
                for l in lines:
                    if "=" in l:
                        k, v = l.split("=", 1)
                        d[k] = v.strip().strip('"')
                info["distro"] = d.get("PRETTY_NAME") or d.get("NAME")
            except Exception:
                info["distro"] = None
    elif system == "Windows":
        info["release"] = platform.release()
    elif system == "Darwin":
        info["mac_ver"] = platform.mac_ver()
    return info

def get_user_and_host():
    return {
        "user": getpass.getuser(),
        "hostname": socket.gethostname(),
        "fqdn": socket.getfqdn(),
    }

def get_ips_and_macs():
    res = []
    try:
        if psutil:
            addrs = psutil.net_if_addrs()
            for iface, addrlist in addrs.items():
                entry = {"interface": iface, "ipv4": [], "ipv6": [], "mac": None}
                for a in addrlist:
                    if a.family == socket.AF_INET:
                        entry["ipv4"].append(a.address)
                    elif a.family == socket.AF_INET6:
                        entry["ipv6"].append(a.address)
                    else:
                        # MAC might show as AF_LINK on some systems
                        if a.address and ":" in a.address:
                            entry["mac"] = a.address
                res.append(entry)
        else:
            # minimal fallback
            hostname = socket.gethostname()
            try:
                ip = socket.gethostbyname(hostname)
            except Exception:
                ip = None
            res.append({"interface": "unknown", "ipv4": [ip] if ip else [], "ipv6": [], "mac": None})
    except Exception:
        pass
    return res

def get_cpu_info():
    info = {}
    try:
        info["logical_cores"] = os.cpu_count()
    except Exception:
        info["logical_cores"] = None
    # try psutil for freq
    if psutil:
        try:
            cpu_freq = psutil.cpu_freq()
            info["max_mhz"] = cpu_freq.max if cpu_freq else None
            info["current_mhz"] = cpu_freq.current if cpu_freq else None
        except Exception:
            pass
        try:
            info["cpu_percent"] = psutil.cpu_percent(interval=0.5, percpu=False)
            info["per_cpu_percent"] = psutil.cpu_percent(interval=0.5, percpu=True)
        except Exception:
            pass
    # model name fallback
    model = None
    if platform.system() == "Linux":
        # try /proc/cpuinfo
        try:
            with open("/proc/cpuinfo", "r", encoding="utf-8", errors="ignore") as f:
                data = f.read()
            for line in data.splitlines():
                if "model name" in line or "Processor" in line:
                    model = line.split(":",1)[1].strip()
                    break
        except Exception:
            pass
    if not model:
        model = platform.processor() or None
    info["model"] = model
    return info

def get_memory_info():
    if psutil:
        vm = psutil.virtual_memory()
        sw = psutil.swap_memory()
        return {
            "total": vm.total,
            "available": vm.available,
            "used": vm.used,
            "percent": vm.percent,
            "swap_total": sw.total,
            "swap_used": sw.used,
            "swap_percent": sw.percent
        }
    return {"total": None}

def get_disks():
    disks = []
    try:
        if psutil:
            for part in psutil.disk_partitions(all=False):
                try:
                    usage = psutil.disk_usage(part.mountpoint)
                except Exception:
                    usage = None
                disks.append({
                    "device": part.device,
                    "mountpoint": part.mountpoint,
                    "fstype": part.fstype,
                    "opts": part.opts,
                    "usage": {
                        "total": usage.total if usage else None,
                        "used": usage.used if usage else None,
                        "free": usage.free if usage else None,
                        "percent": usage.percent if usage else None
                    } if usage else None
                })
        else:
            # fallback: shutil.disk_usage for root
            try:
                usage = shutil.disk_usage("/")
                disks.append({"device": "/", "usage": {"total": usage.total, "used": usage.used, "free": usage.free}})
            except Exception:
                pass
    except Exception:
        pass
    return disks

def get_uptime_and_procs():
    info = {}
    try:
        if psutil:
            boot = psutil.boot_time()
            info["boot_time"] = datetime.datetime.fromtimestamp(boot).isoformat()
            info["uptime_seconds"] = int(time.time() - boot)
            info["process_count"] = len(psutil.pids())
        else:
            info["boot_time"] = None
    except Exception:
        info["boot_time"] = None
    return info

def get_gpu_info():
    gpus = []
    # Try GPUtil
    try:
        if GPUtil:
            for g in GPUtil.getGPUs():
                gpus.append({
                    "id": g.id,
                    "name": g.name,
                    "load": g.load,
                    "memoryTotalMB": g.memoryTotal,
                    "memoryUsedMB": g.memoryUsed,
                    "memoryFreeMB": g.memoryFree,
                    "temperatureC": getattr(g, "temperature", None)
                })
            if gpus:
                return gpus
    except Exception:
        pass
    # Try nvidia-smi
    try:
        out = subprocess.check_output(["nvidia-smi", "--query-gpu=index,name,memory.total,memory.used,utilization.gpu,temperature.gpu", "--format=csv,noheader,nounits"], stderr=subprocess.DEVNULL, universal_newlines=True, timeout=2)
        for line in out.splitlines():
            parts = [p.strip() for p in line.split(",")]
            if len(parts) >= 6:
                gpus.append({
                    "id": parts[0],
                    "name": parts[1],
                    "memoryTotalMB": parts[2],
                    "memoryUsedMB": parts[3],
                    "util_percent": parts[4],
                    "temperatureC": parts[5]
                })
        if gpus:
            return gpus
    except Exception:
        pass
    return gpus  # empty list if none found

def python_and_packages_info():
    info = {"python_version": platform.python_version()}
    # list top-level pip packages if pip available
    try:
        import pkg_resources
        d = {}
        for p in pkg_resources.working_set:
            d[p.project_name] = p.version
        info["installed_packages_count"] = len(d)
        # don't dump all packages by default to avoid huge output; include a short sample
        sample = dict(list(d.items())[:25])
        info["packages_sample"] = sample
    except Exception:
        info["installed_packages_count"] = None
    return info

def get_additional_info():
    res = {}
    # uptime string
    try:
        if os.name == "posix":
            out = subprocess.check_output(["uptime", "-p"], universal_newlines=True, stderr=subprocess.DEVNULL).strip()
            res["uptime_pretty"] = out
    except Exception:
        res["uptime_pretty"] = None
    # mount points (Linux)
    try:
        if os.path.exists("/proc/mounts"):
            res["mounts"] = read_file_first_line("/proc/mounts")  # just a sample line
    except Exception:
        pass
    return res

def humanize_bytes(n):
    if n is None:
        return None
    n = float(n)
    for unit in ["B","KB","MB","GB","TB","PB"]:
        if n < 1024:
            return f"{n:.2f} {unit}"
        n /= 1024
    return f"{n:.2f} EB"

def gather_system_report():
    report = {}
    report["collected_at"] = datetime.datetime.utcnow().isoformat() + "Z"
    report["os"] = get_os_info()
    report["user_host"] = get_user_and_host()
    report["network"] = get_ips_and_macs()
    report["cpu"] = get_cpu_info()
    report["memory"] = get_memory_info()
    report["disks"] = get_disks()
    report["uptime_procs"] = get_uptime_and_procs()
    report["gpu"] = get_gpu_info()
    report["python"] = python_and_packages_info()
    report["extra"] = get_additional_info()
    return report

def print_report(prep):
    print("="*60)
    print("SYSTEM REPORT")
    print("="*60)
    print(f"Collected: {prep['collected_at']}")
    osinfo = prep["os"]
    print(f"OS: {osinfo.get('system')} - {osinfo.get('distro') or osinfo.get('platform')}")
    print(f"Kernel: {osinfo.get('kernel')}  Arch: {osinfo.get('architecture')}")
    uh = prep["user_host"]
    print(f"User: {uh.get('user')}  Host: {uh.get('hostname')}  FQDN: {uh.get('fqdn')}")
    print("-"*60)
    print("Network interfaces:")
    for n in prep["network"]:
        print(f"  {n['interface']}: ipv4={n.get('ipv4')} ipv6={n.get('ipv6')} mac={n.get('mac')}")
    print("-"*60)
    cpu = prep["cpu"]
    print(f"CPU: {cpu.get('model')}  Cores(logical): {cpu.get('logical_cores')}")
    if cpu.get("current_mhz"): print(f"  Frequency (MHz): current={cpu.get('current_mhz')} max={cpu.get('max_mhz')}")
    if cpu.get("cpu_percent") is not None: print(f"  CPU usage: {cpu.get('cpu_percent')}%")
    print("-"*60)
    mem = prep["memory"]
    if mem.get("total"):
        print(f"Memory: {humanize_bytes(mem['total'])}  Used: {humanize_bytes(mem.get('used'))}  Available: {humanize_bytes(mem.get('available'))}  Usage: {mem.get('percent')}%")
    else:
        print("Memory: unavailable (install psutil for details)")
    print("-"*60)
    print("Disks:")
    for d in prep["disks"]:
        u = d.get("usage")
        if u:
            print(f"  {d.get('device')} mounted on {d.get('mountpoint')} size={humanize_bytes(u['total'])} used={humanize_bytes(u['used'])} free={humanize_bytes(u['free'])} ({u['percent']}%)")
        else:
            print(f"  {d.get('device')} mounted on {d.get('mountpoint')} type={d.get('fstype')}")
    print("-"*60)
    upt = prep["uptime_procs"]
    print(f"Boot time: {upt.get('boot_time')}  Uptime seconds: {upt.get('uptime_seconds')}")
    print(f"Process count: {upt.get('process_count')}")
    print("-"*60)
    if prep["gpu"]:
        print("GPUs detected:")
        for g in prep["gpu"]:
            print(" ", g)
    else:
        print("No GPUs detected or no GPU tools available (nvidia-smi / GPUtil).")
    print("-"*60)
    py = prep["python"]
    print(f"Python: {py.get('python_version')}  Installed packages (sample {len(py.get('packages_sample',{}))}):")
    for k,v in py.get("packages_sample", {}).items():
        print(f"  {k}=={v}")
    print("="*60)
    print("Full JSON report saved to system_report.json")
    print("="*60)

def save_json(report, path="system_report.json"):
    try:
        with open(path, "w", encoding="utf-8") as f:
            json.dump(report, f, indent=2, ensure_ascii=False)
    except Exception as e:
        print("Failed to save JSON:", e)

def main():
    report = gather_system_report()
    print_report(report)
    save_json(report)

if __name__ == "__main__":
    main()
