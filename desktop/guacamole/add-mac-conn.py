#!/usr/bin/env python3
# Add a VNC connection "macOS (Proxmox)" to Guacamole's user-mapping.xml. Run in ~/desktop on the host; the VNC password is read from stdin.
# PVE_HOST = address of the Proxmox host (QEMU VNC port of the macOS VM, default 5977).
import html, os, sys
p='guac-home/user-mapping.xml'; s=open(p).read()
pw=sys.stdin.read().strip()
if 'name="macOS (Proxmox)"' not in s:
    blk=f'''    <connection name="macOS (Proxmox)">
      <protocol>vnc</protocol>
      <param name="hostname">{os.environ["PVE_HOST"]}</param>
      <param name="port">{os.environ.get("MAC_VNC_PORT", "5977")}</param>
      <param name="password">{html.escape(pw)}</param>
      <param name="color-depth">24</param>
      <param name="cursor">remote</param>
    </connection>
'''
    s=s.replace('  </authorize>',blk+'  </authorize>'); open(p,'w').write(s)
print('connections:', s.count('<connection '))
