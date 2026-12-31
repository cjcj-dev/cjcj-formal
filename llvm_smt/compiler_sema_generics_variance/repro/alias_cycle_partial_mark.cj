// A->B, A->C, B->A, C->B. The DFS marks A and B but not C. Expect a cycle error, not a hang.
type A<T> = (B<T>, C<T>)
type B<T> = Array<A<T>>
type C<T> = Array<B<T>>
main(): Int64 { return 0 }
