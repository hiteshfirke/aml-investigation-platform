from __future__ import annotations

from aml_simulator.scenarios.circular_transfer import CircularTransferScenario
from aml_simulator.scenarios.cross_border_chain import CrossBorderScenario
from aml_simulator.scenarios.dormant_activation import DormantActivationScenario
from aml_simulator.scenarios.funnel import FunnelScenario
from aml_simulator.scenarios.layering import LayeringScenario
from aml_simulator.scenarios.money_mule import MoneyMuleScenario
from aml_simulator.scenarios.shell_company import ShellCompanyScenario
from aml_simulator.scenarios.structuring import StructuringScenario

SCENARIO_MAP = {
    "money_mule": MoneyMuleScenario,
    "structuring": StructuringScenario,
    "layering": LayeringScenario,
    "circular_transfer": CircularTransferScenario,
    "dormant_account_activation": DormantActivationScenario,
    "funnel_account": FunnelScenario,
    "shell_company": ShellCompanyScenario,
    "cross_border_chain": CrossBorderScenario,
}
