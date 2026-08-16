from .money_mule import MoneyMuleScenario
from .structuring import StructuringScenario
from .layering import LayeringScenario
from .circular_transfer import CircularTransferScenario
from .dormant_activation import DormantActivationScenario
from .funnel import FunnelScenario
from .shell_company import ShellCompanyScenario
from .cross_border_chain import CrossBorderScenario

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
