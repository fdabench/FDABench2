import re
import sys

p = sys.argv[1]
s = open(p).read()
if "sandbox_no_web = true" not in s:
    s = re.sub(r"^web_search\s*=.*$", "", s, flags=re.M)
    flags = ("web_search_request = false\nweb_search_cached = false\nstandalone_web_search = false\nsearch_tool = false\n"
             "browser_use = false\nbrowser_use_external = false\ncomputer_use = false\nnetwork_proxy = false\n")
    head, sep, tail = s.partition("[features]")
    s = 'web_search = "disabled"\nsandbox_no_web = true\n' + head + ("[features]\n" + flags + tail if sep else "\n[features]\n" + flags)
    open(p, "w").write(s)
