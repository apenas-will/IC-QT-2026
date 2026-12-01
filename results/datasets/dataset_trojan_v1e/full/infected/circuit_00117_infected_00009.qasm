OPENQASM 2.0;
include "qelib1.inc";
qreg q[11];
u(0,0,-pi/2) q[9];
cx q[3],q[9];
u(0,0,pi/2) q[9];
