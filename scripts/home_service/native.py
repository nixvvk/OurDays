"""Per-user service registration. No shell command interpolation or stored password."""
import os
from pathlib import Path
import plistlib
import subprocess
import sys

LABEL = "dev.ourdays.album"


def plist(command, user=None, *, limits=True):
    spec = dict(Label=LABEL, ProgramArguments=command, RunAtLoad=True,
                KeepAlive={"SuccessfulExit": False}, ThrottleInterval=10)
    if limits:
        spec["SoftResourceLimits"] = {"NumberOfFiles": 10240}
    if user:
        spec["UserName"] = user
    return plistlib.dumps(spec)


def unit(command, *, limits=True):
    def quoted(s):
        if any(ord(c) < 32 for c in s):
            raise ValueError("Invalid service path")
        return '"' + s.replace("\\", "\\\\").replace('"', '\\"').replace("%", "%%").replace("$", "$$") + '"'
    limit = "LimitNOFILE=10240\n" if limits else ""
    return ("[Unit]\nDescription=Our Days home album\n[Service]\nExecStart=" +
            " ".join(map(quoted, command)) +
            "\nRestart=on-failure\nRestartSec=10\nUMask=0077\n" + limit + "NoNewPrivileges=yes\n"
            "IPAddressDeny=any\nIPAddressAllow=localhost link-local 10.0.0.0/8 172.16.0.0/12 192.168.0.0/16 fc00::/7\n"
            "StandardOutput=null\nStandardError=null\n[Install]\nWantedBy=default.target\n")


WINDOWS = r"""
$ErrorActionPreference = 'Stop'
$id = [Security.Principal.WindowsIdentity]::GetCurrent()
$name = 'OurDays-' + $id.User.Value
if ($env:OURDAYS_ACTION -eq 'check') {
    if (Get-ScheduledTask -TaskPath '\' | Where-Object { $_.TaskName -eq $name }) { throw 'An Our Days task already exists' }
    $admin = [Security.Principal.WindowsBuiltInRole]::Administrator
    if ($env:OURDAYS_BOOT -eq 'yes' -and -not ([Security.Principal.WindowsPrincipal]$id).IsInRole($admin)) {
        throw 'Run in an elevated PowerShell to use --boot'
    }
    exit
}
$argsLine = '-I -B "' + $env:OURDAYS_HOST + '"'
if ($env:OURDAYS_ACTION -eq 'remove') {
    if ($env:OURDAYS_MISSING -eq 'yes' -and
        -not (Get-ScheduledTask -TaskPath '\' | Where-Object { $_.TaskName -eq $name })) { exit }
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


def user_bus():
    """The variables systemctl --user needs. An account without a desktop sign-in often lacks both."""
    directory = Path("/run/user") / str(os.getuid())
    if (directory / "bus").is_socket():
        return dict(os.environ, XDG_RUNTIME_DIR=str(directory), DBUS_SESSION_BUS_ADDRESS=f"unix:path={directory / 'bus'}")
    if (directory / "systemd" / "private").is_socket():
        env = {k: v for k, v in os.environ.items() if k != "DBUS_SESSION_BUS_ADDRESS"}
        env["XDG_RUNTIME_DIR"] = str(directory)
        return env
    raise RuntimeError(
        "No service manager runs for this account. Sign in to it once, or run "
        "`sudo loginctl enable-linger $USER` (on Ubuntu/Debian without a desktop, if it still fails, run "
        "`sudo apt install dbus-user-session` and sign in again). "
        "/ Для цього облікового запису не працює служба користувача. Увійдіть у нього або виконайте "
        "`sudo loginctl enable-linger $USER` (на Ubuntu/Debian без графічного інтерфейсу, якщо не допоможе, "
        "виконайте `sudo apt install dbus-user-session` і увійдіть знову)."
    )


def check(root, boot):
    """Whether this account can register the service. Registers and writes nothing."""
    register(root, sys._base_executable, boot, check_only=True)


def register(root, python, boot, remove=False, check_only=False, missing_ok=False):
    """`missing_ok` is for a removal after a command that was cut off: perhaps nothing, or only half, is registered."""
    host = str(root / "host.py")
    command = [python, "-I", "-B", host]
    run = subprocess.check_call
    if sys.platform == "win32":
        env = dict(os.environ, OURDAYS_EXE=python, OURDAYS_HOST=host,
                   OURDAYS_BOOT="yes" if boot else "no", OURDAYS_MISSING="yes" if missing_ok else "no",
                   OURDAYS_ACTION="check" if check_only else "remove" if remove else "install")
        run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", WINDOWS], env=env)
        return
    if sys.platform == "darwin":
        import pwd
        user = pwd.getpwuid(os.getuid()).pw_name
        parent = Path("/Library/LaunchDaemons") if boot else Path.home() / "Library/LaunchAgents"
        path = parent / (LABEL + ".plist")
        owner = user if boot else None
        data = plist(command, owner)
        allowed = {data, plist(command, owner, limits=False)}
        domain = "system" if boot else f"gui/{os.getuid()}"
        ctl = (["/usr/bin/sudo"] if boot else []) + ["/bin/launchctl"]
        if remove:
            if missing_ok and not os.path.lexists(path):
                return
            if path.is_symlink() or path.read_bytes() not in allowed:
                raise RuntimeError("Service definition changed")
            (subprocess.call if missing_ok else run)(ctl + ["bootout", domain, str(path)])
            if boot:
                run(["/usr/bin/sudo", "/bin/rm", str(path)])
            else:
                path.unlink()
        else:
            if path.exists() or path.is_symlink():
                raise RuntimeError("Launch job already exists")
            if check_only:
                # sudo asks for its password here, before the downloads, and may ask again after a long one.
                if boot:
                    run(["/usr/bin/sudo", "-v"])
                    return
                try:
                    run(ctl + ["print", domain], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                except subprocess.CalledProcessError:
                    raise RuntimeError("This account is not signed in on the Mac's own screen. Sign in there first, or use "
                                       "--boot. / Цей обліковий запис не ввійшов на екрані Mac. Увійдіть там або "
                                       "скористайтеся --boot.") from None
                return
            if boot:
                # The OS reads a root-owned definition, then drops to this user.
                # Pass immutable generated bytes on stdin, never a user-writable plist.
                subprocess.run(["/usr/bin/sudo", "/usr/bin/tee", str(path)],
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
    env = user_bus()
    path = Path.home() / ".config/systemd/user/ourdays.service"
    if remove:
        if missing_ok and not os.path.lexists(path):
            run(ctl + ["daemon-reload"], env=env)
            return
        allowed = {unit(command).encode("utf-8"), unit(command, limits=False).encode("utf-8")}
        if path.is_symlink() or path.read_bytes() not in allowed:
            raise RuntimeError("Service definition changed")
        run(ctl + ["disable", "--now", path.name], env=env)
        path.unlink()
        run(ctl + ["daemon-reload"], env=env)
    else:
        state = subprocess.check_output(ctl + ["show", "--property=LoadState", "--value", path.name], env=env)
        if state.strip() != b"not-found" or path.exists() or path.is_symlink():
            raise RuntimeError("An existing service uses this name")
        if check_only:
            return
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("x", encoding="utf-8") as stream:
            stream.write(unit(command))
        run(ctl + ["daemon-reload"], env=env)
        run(ctl + ["enable", "--now", path.name], env=env)
