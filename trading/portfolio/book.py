"""Create and value a virtual portfolio in cents."""


from trading.portfolio.quantity import amount


def portfolio(config):
    return dict(cash=config["capital"], holdings={}, history={}, halted=False,
                entries=0, realized=0, start=config["capital"])


def equity(book):
    return book["cash"] + sum(amount(p["mark"], p["qty"]) for p in book["holdings"].values())
