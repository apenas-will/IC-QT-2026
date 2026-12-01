OPENQASM 2.0;
include "qelib1.inc";
qreg q[7];
u(0,0,-pi/2) q[4];
cx q[1],q[4];
u(0,0,pi/2) q[4];
