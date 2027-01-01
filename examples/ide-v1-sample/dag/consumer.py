# NOL-DEPS: ["dag/leaf.py"]
def build(deps):
    return (2+sum(deps)) % 1000000007
