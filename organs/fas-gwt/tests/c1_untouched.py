import sys; sys.path.insert(0, __file__.rsplit('/tests/', 1)[0])
from fas.runtime import ENGINE_HASH
from fas.language import BOOK_HASH
assert ENGINE_HASH == '3ffdc0f06399c81c8e934e9bb21b7de4035d8ee8b4775f4e11bc16d8d1f2763e', ENGINE_HASH
assert BOOK_HASH == '4dde27daa0db65ca4cbdf718a52583f77fa8997012fbc486936384a313697568'
print('C1 interpreter and codebook untouched')
