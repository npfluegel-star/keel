class Account:
    """A simple account with deposit/withdraw, balance, and a transaction history."""

    def __init__(self):
        self._balance = 0
        self.history = []

    @property
    def balance(self):
        return self._balance

    def deposit(self, amount):
        self._validate(amount)
        self._balance += amount
        self.history.append(("deposit", amount))

    def withdraw(self, amount):
        self._validate(amount)
        if amount > self._balance:
            raise ValueError("insufficient funds")
        self._balance -= amount
        self.history.append(("withdraw", amount))

    @staticmethod
    def _validate(amount):
        if type(amount) is not int or amount <= 0:
            raise ValueError("amount must be a positive int")
