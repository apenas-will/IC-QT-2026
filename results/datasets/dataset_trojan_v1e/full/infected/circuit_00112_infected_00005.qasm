OPENQASM 2.0;
include "qelib1.inc";
qreg q[15];
u(0,0,pi/8) q[4];
cx q[4],q[14];
u(0,0,-pi/8) q[14];
cx q[4],q[14];
u(0,0,pi/8) q[14];
