from modules.linux.ai.module import AIStackModule
from modules.linux.programs.colab import ColabModule
from modules.linux.programs.docker import DockerModule
from modules.linux.programs.home_manager import HomeManagerModule
from modules.linux.programs.huggingface import HuggingFaceModule
from modules.linux.programs.koreader_sync.module import KoreaderSyncModule
from modules.linux.programs.rustdesk import RustDeskModule
from modules.linux.programs.ssh import SSHModule
from modules.linux.programs.storage import StorageModule
from modules.linux.programs.titan_backup.module import TitanBackupModule
from modules.linux.programs.titan_copy.module import TitanCopyModule
from modules.linux.programs.watchtower.module import WatchtowerModule
from modules.linux.programs.xfce.module import XfceModule
from modules.linux.services.alloy import AlloyModule
from modules.linux.services.egress_watch import EgressWatchModule
from modules.linux.services.fleet_check.module import FleetCheckModule
from modules.linux.services.image_scan import ImageScanModule
from modules.linux.services.perf_counters import PerfCountersModule
from modules.linux.services.tailscale import TailscaleModule
from modules.linux.services.titan_mount import TitanMountModule
from modules.linux.services.wifi_power_save import WiFiPowerSaveModule

# Initialize modules
ssh = SSHModule()
home_manager = HomeManagerModule(profile="terra")
storage = StorageModule()
titan = TitanMountModule(hard=True)
tailscale = TailscaleModule()
wifi_power_save = WiFiPowerSaveModule()
perf_counters = PerfCountersModule()
docker = DockerModule()
kosync = KoreaderSyncModule()
watchtower = WatchtowerModule()
titan_backup = TitanBackupModule()
titan_copy = TitanCopyModule()
hf = HuggingFaceModule()
colab = ColabModule()
rustdesk = RustDeskModule()
xfce = XfceModule()
ai = AIStackModule()
# Terra's Docker uses the json-file log driver, so read containers too.
alloy = AlloyModule(docker=True)
# Nightly scan of running images against Vincent's Trivy server.
image_scan = ImageScanModule()

# Deploy system foundations
ssh.deploy()
home_manager.install()
home_manager.update()
storage.deploy()
titan.deploy()
tailscale.deploy()
wifi_power_save.deploy()
perf_counters.deploy()

# Deploy infrastructure
docker.deploy()
alloy.deploy()
# Learning from 2026-12-21; docs/security.md#egress-watch. Kernel 7.2 is untested with Falco.
EgressWatchModule(host="terra").deploy()
image_scan.deploy()
# Daily fleet report to Gotify; docs/fleet-check.md.
FleetCheckModule().deploy()

# Deploy services
kosync.deploy()
watchtower.deploy()
titan_backup.deploy()
titan_copy.deploy()

# Deploy independent AI tooling, then the inference and agent stack.
hf.deploy()
colab.deploy()
rustdesk.deploy()
xfce.deploy()
ai.deploy()
