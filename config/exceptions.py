class BusinessRuleError(Exception):
    """A business rule was broken.

    Raised by services. It knows nothing about HTTP: the web views show it as a
    form error, and the API maps it to a 4xx response in one place.
    """

    def __init__(self, message, *, code="business_rule_violation"):
        super().__init__(message)
        self.message = message
        self.code = code
