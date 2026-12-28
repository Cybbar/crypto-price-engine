"""Run continuous, single-position account backtests on the existing research window."""

import argparse
import csv
import gzip
from contextlib import ExitStack
from pathlib import Path

import pandas as pd

from .account_backtest import BTC_STEP, prepare_bars, run_account
from .futures_inputs import FUNDING_FILE, STRATEGIES
from ..paper.trade_close import positive_decimal


def configurations(strategy, policy):
    if policy in ("both", "bracket"):
        yield from strategy.EXIT_COMBINATIONS
    if policy in ("both", "stop_only"):
        for stop in sorted({pair[0] for pair in strategy.EXIT_COMBINATIONS}):
            yield stop, None


def replay_accounts(strategies, policy, initial_cash, step):
    events = pd.read_csv(FUNDING_FILE)
    for name in strategies:
        strategy = STRATEGIES[name]
        frame = strategy.generate_signals(strategy.load_data())
        # Use pre-period history for indicators only. Carry balances across folds.
        start = int(len(frame) * strategy.INITIAL_TRAIN_FRACTION)
        bars = prepare_bars(frame.iloc[start:], events)
        for stop, target in configurations(strategy, policy):
            account = f"{name}_{stop:g}x{target:g}" if target else f"{name}_{stop:g}_stop"
            yield account, name, run_account(
                bars, stop, target, initial_cash=initial_cash,
                quantity_step=step, horizon=strategy.HORIZON,
            )


def write_rows(stream, account, rows):
    if not rows:
        return
    writer = csv.DictWriter(stream, fieldnames=["account", *rows[0]])
    if stream.tell() == 0:
        writer.writeheader()
    writer.writerows({"account": account, **row} for row in rows)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--strategy", choices=["all", *STRATEGIES], default="all")
    parser.add_argument("--exit-policy", choices=["both", "bracket", "stop_only"], default="both")
    parser.add_argument("--initial-cash", default="1000", help="Starting simulated USDT per account")
    parser.add_argument("--quantity-step", default=str(BTC_STEP), help="Simulated BTC lot increment")
    parser.add_argument("--output", type=Path, help="New directory for summary, trades and hourly equity")
    args = parser.parse_args()
    strategies = STRATEGIES if args.strategy == "all" else [args.strategy]
    try:
        cash = positive_decimal(args.initial_cash, "initial cash")
        step = positive_decimal(args.quantity_step, "quantity step")
    except ValueError as exc:
        parser.error(str(exc))

    with ExitStack() as stack:
        if args.output:
            try:
                args.output.mkdir(parents=True, exist_ok=False)
            except FileExistsError:
                parser.error(f"Output path exists. Choose a new directory: {args.output}")
            summary = stack.enter_context((args.output / "summary.csv").open("x", newline=""))
            trades = stack.enter_context((args.output / "trades.csv").open("x", newline=""))
            equity = stack.enter_context(gzip.open(
                args.output / "equity.csv.gz", "xt", newline="", compresslevel=2
            ))

        print(f"{'Account':<22} {'Trades':>6} {'Final USDT':>12} {'Return':>9} "
              f"{'Drawdown':>10} {'End trade P&L':>15}")
        for account, name, result in replay_accounts(strategies, args.exit_policy, cash, step):
            row = {"strategy": name, **result.summary}
            print(f"{account:<22} {row['trades']:>6} {row['final_cash']:>12.2f} "
                  f"{row['return_pct']:>8.2f}% {row['max_drawdown_pct']:>9.2f}% "
                  f"{row['terminal_trade_net_pnl']:>15.2f}")
            if args.output:
                write_rows(summary, account, [row])
                write_rows(trades, account, result.trades)
                write_rows(equity, account, result.equity)
    print("End trade P&L includes fees and funding for positions closed by the data cutoff.")


if __name__ == "__main__":
    main()
