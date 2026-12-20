#!/usr/bin/env python3
# Add an RDP connection "Windows 11 (Proxmox)" (user agent) to Guacamole's user-mapping.xml. Run in ~/desktop on the host; the password is read from stdin.
# PVE_HOST = address that forwards to the Windows VM's RDP port (default 13389).
import html, os, sys
p='guac-home/user-mapping.xml'; s=open(p).read()
pw=sys.stdin.read().strip()
if 'name="Windows 11 (Proxmox)"' not in s:
    blk=f'''    <connection name="Windows 11 (Proxmox)">
      <protocol>rdp</protocol>
      <param name="hostname">{os.environ["PVE_HOST"]}</param>
      <param name="port">{os.environ.get("WIN_RDP_PORT", "13389")}</param>
      <param name="username">agent</param>
      <param name="password">{html.escape(pw)}</param>
      <param name="security">any</param>
      <param name="ignore-cert">true</param>
      <param name="resize-method">display-update</param>
      <param name="color-depth">24</param>
      <param name="enable-wallpaper">false</param>
      <param name="enable-theming">false</param>
    </connection>
'''
    s=s.replace('  </authorize>',blk+'  </authorize>'); open(p,'w').write(s)
print('connections:', s.count('<connection '))
