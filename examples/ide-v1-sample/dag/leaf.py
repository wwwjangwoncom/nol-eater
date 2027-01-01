# NOL-DEPS: []
def build(deps):
    return (1+sum(deps)) % 1000000007
