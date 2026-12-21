import sys
from collections import Counter
import gguf

def main(path):
    r = gguf.GGUFReader(path)
    names = [t.name for t in r.tensors]
    print("file:", path)
    print("meta keys:", list(r.fields.keys()))
    print("tensors:", len(names))
    for n in names[:20]:
        print("   ", n)
    pref = Counter(".".join(n.split(".")[:2]) for n in names)
    print("top prefixes:", pref.most_common(15))

if __name__ == "__main__":
    main(sys.argv[1])
