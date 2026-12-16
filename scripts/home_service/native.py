"""Per-user service registration. No shell command interpolation or stored password."""
import os
from pathlib import Path
import plistlib
import re
import subprocess
import sys

LABEL = "dev.ourdays.album"


def plist(command, user=None, suffix=""):
    spec = dict(Label=LABEL + suffix, ProgramArguments=command, RunAtLoad=True,
                KeepAlive={"SuccessfulExit": False}, ThrottleInterval=10)
    if user:
        spec["UserName"] = user
    return plistlib.dumps(spec)


def unit(command):
    def quoted(s):
        if any(ord(c) < 32 for c in s):
            raise ValueError("Invalid service path")
        return '"' + s.replace("\\", "\\\\").replace('"', '\\"').replace("%", "%%").replace("$", "$$") + '"'
    return ("[Unit]\nDescription=Our Days home album\n[Service]\nExecStart=" +
            " ".join(map(quoted, command)) +
            "\nRestart=on-failure\nRestartSec=10\nUMask=0077\nNoNewPrivileges=yes\n"
            "IPAddressDeny=any\nIPAddressAllow=localhost link-local 10.0.0.0/8 172.16.0.0/12 192.168.0.0/16 fc00::/7\n"
            "StandardOutput=null\nStandardError=null\n[Install]\nWantedBy=default.target\n")


WINDOWS = r"""
$ErrorActionPreference = 'Stop'
$id = [Security.Principal.WindowsIdentity]::GetCurrent()
$name = 'OurDays-' + $id.User.Value + $env:OURDAYS_SUFFIX
if ($env:OURDAYS_ACTION -eq 'check') {
    if (Get-ScheduledTask -TaskPath '\' | Where-Object { $_.TaskName -eq $name }) { throw 'Task exists' }
    if ($env:OURDAYS_BOOT -eq 'yes' -and -not ([Security.Principal.WindowsPrincipal]$id).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) { throw 'Elevate before using --boot' }
    exit
}
$argsLine = '-I -B "' + $env:OURDAYS_HOST + '"'
if ($env:OURDAYS_ACTION -eq 'remove') {
    $job = Get-ScheduledTask -TaskName $name -TaskPath '\'
    if ($job.Actions.Count -ne 1 -or $job.Actions[0].Arguments -ne $argsLine -or
        $job.Actions[0].Execute -ne $env:OURDAYS_EXE) { throw 'Unexpected task' }
    Unregister-ScheduledTask -TaskName $name -TaskPath '\' -Confirm:$false
    exit
}
$action = New-ScheduledTaskAction -Execute $env:OURDAYS_EXE -Argument $argsLine
if ($env:OURDAYS_BOOT -eq 'yes') {
    $trigger = New-ScheduledTaskTrigger -AtStartup
    $logon = 'S4U'
} else {
    $trigger = New-ScheduledTaskTrigger -AtLogOn -User $id.Name
    $logon = 'Interactive'
}
$principal = New-ScheduledTaskPrincipal -UserId $id.Name -LogonType $logon -RunLevel Limited
$settings = New-ScheduledTaskSettingsSet -ExecutionTimeLimit ([TimeSpan]::Zero) -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -RestartCount 3 -RestartInterval (New-TimeSpan -Minutes 1)
Register-ScheduledTask -TaskName $name -TaskPath '\' -Action $action -Trigger $trigger -Settings $settings -Principal $principal | Out-Null
Start-ScheduledTask -TaskName $name -TaskPath '\'
"""


def instance_suffix(instance):
    if not instance:
        return ""
    if not re.fullmatch("[a-z][a-z0-9-]{0,23}", instance):
        raise ValueError("Use a short instance name starting with a lowercase letter (a-z, 0-9, hyphen, up to 24)")
    return "-" + instance


def user_bus():
    # A headless account often lacks the two variables normally set at login.
    directory = Path("/run/user") / str(os.getuid())
    if not (directory / "bus").is_socket() or directory.stat().st_uid != os.getuid():
        raise RuntimeError("No user service bus. Start the user manager or enable linger for this account. "
                           "/ Запустіть службу користувача або увімкніть linger.")
    return dict(os.environ, XDG_RUNTIME_DIR=str(directory),
                DBUS_SESSION_BUS_ADDRESS="unix:path=" + str(directory / "bus"))


def preflight(root, boot, instance=""):
    register(root, sys._base_executable, boot, instance=instance, check_only=True)


def register(root, python, boot, remove=False, instance="", check_only=False):
    suffix = instance_suffix(instance)
    host = str(root / "host.py")
    command = [python, "-I", "-B", host]
    run = subprocess.check_call
    if sys.platform == "win32":
        env = dict(os.environ, OURDAYS_EXE=python, OURDAYS_HOST=host,
                   OURDAYS_BOOT="yes" if boot else "no",
                   OURDAYS_SUFFIX=suffix, OURDAYS_ACTION="check" if check_only else "remove" if remove else "install")
        run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", WINDOWS], env=env)
        return
    if sys.platform == "darwin":
        import pwd
        user = pwd.getpwuid(os.getuid()).pw_name
        parent = Path("/Library/LaunchDaemons") if boot else Path.home() / "Library/LaunchAgents"
        path = parent / (LABEL + suffix + ".plist")
        data = plist(command, user if boot else None, suffix)
        domain = "system" if boot else f"gui/{os.getuid()}"
        ctl = (["/usr/bin/sudo", "-n"] if boot and not remove else ["/usr/bin/sudo"] if boot else []) + ["/bin/launchctl"]
        if remove:
            if path.is_symlink() or path.read_bytes() != data:
                raise RuntimeError("Service definition changed")
            run(ctl + ["bootout", domain, str(path)])
            if boot:
                run(["/usr/bin/sudo", "/bin/rm", str(path)])
            else:
                path.unlink()
        else:
            if path.exists() or path.is_symlink():
                raise RuntimeError("Launch job already exists")
            if check_only:
                if boot:
                    run(["/usr/bin/sudo", "-n", "-v"])
                else:
                    run(ctl + ["print", domain], stdout=subprocess.DEVNULL)
                return
            if boot:
                # The OS reads a root-owned definition, then drops to this user.
                # Pass immutable generated bytes on stdin, never a user-writable plist.
                subprocess.run(["/usr/bin/sudo", "-n", "/usr/bin/tee", str(path)],
                               input=data, stdout=subprocess.DEVNULL, check=True)
            else:
                parent.mkdir(parents=True, exist_ok=True)
                with path.open("xb") as stream:
                    stream.write(data)
            run(ctl + ["bootstrap", domain, str(path)])
        return
    if not sys.platform.startswith("linux"):
        raise RuntimeError("This host has no supported service manager")
    if boot and not remove:
        linger = subprocess.check_output(["loginctl", "show-user", str(os.getuid()),
                                          "-p", "Linger", "--value"])
        if linger.strip() != b"yes":
            raise RuntimeError("Enable lingering for this user before using --boot")
    ctl = ["systemctl", "--user"]
    path = Path.home() / ".config/systemd/user" / ("ourdays" + suffix + ".service")
    env = user_bus()
    def run(command):
        subprocess.check_call(command, env=env)
    if remove:
        if path.is_symlink() or path.read_bytes() != unit(command).encode():
            raise RuntimeError("Service definition changed")
        run(ctl + ["disable", "--now", path.name])
        path.unlink()
        run(ctl + ["daemon-reload"])
    else:
        state = subprocess.check_output(ctl + ["show", "--property=LoadState", "--value", path.name], env=env)
        if state.strip() != b"not-found" or path.exists() or path.is_symlink():
            raise RuntimeError("An existing service uses this name")
        if check_only:
            return
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("x", encoding="utf-8") as stream:
            stream.write(unit(command))
        run(ctl + ["daemon-reload"])
        run(ctl + ["enable", "--now", path.name])
