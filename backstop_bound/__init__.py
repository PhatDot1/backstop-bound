"""backstop-bound: loss bound and safe open-interest cap for liquidation-backstop vaults."""

from .model import (  # noqa: F401
    attacker_profit,
    attacker_profit_best,
    attacker_profit_withdraw,
    backstop_fraction,
    griefing_factor,
    is_profitable,
    maintenance_fraction,
    manipulation_cost_linear,
    max_profit_bucket,
    max_vault_loss_for_budget,
    optimal_attack_linear,
    safe_cap,
    safe_cap_bucket,
    safe_cap_withdraw,
    safe_cap_linear,
    safe_cap_numeric,
    safe_cap_power,
    safe_cap_walkaway,
    vault_loss,
    vault_loss_from_breakeven,
)
from .book import Book, cheapest_majority, linear_book, oracle_cost, weighted_median_upper  # noqa: F401

__version__ = "0.2.3"
