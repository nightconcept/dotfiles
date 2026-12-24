require("windows.backends")
require("windows.forts")
require("windows.packages.scoop")
require("windows.packages.winget")
require("windows.packages.npm")
require("windows.packages.snowfort")
require("windows.packages.snowfort_private")
require("windows.system")
require("windows.desktop")
require("windows.startup")

-- Per-host extras (windows/hosts/<name>.lua). Hosts without a file get only the shared set.
local hosts = { celes = true }
local host = yuki.hostname():lower()
if hosts[host] then require("windows.hosts." .. host) end
