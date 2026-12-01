class ArchiveError(Exception):
    """An actionable error whose message contains no source credentials."""


class OperationStopped(ArchiveError):
    """Stop the whole operation rather than treating one resource as absent."""


class OperationCancelled(OperationStopped):
    key = 'operationCancelled'

    def __init__(self):
        super().__init__('Operation cancelled. Verified and partial files have been preserved.')


class LimitExceeded(OperationStopped):
    key = 'operationLimit'

    def __init__(self, reason):
        self.reason = reason
        self.params = {'reason': reason}
        super().__init__('Operation stopped by the %s limit. Files have been preserved.' % reason)
